import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
// eslint-disable-next-line import-x/named
import useUser, { useUserMock } from 'kolibri/composables/useUser';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import makeStore from '../../../__tests__/utils/makeStore';
import { PageNames } from '../../../constants';
import Init from '../Init';
import Preview from '../Preview';
import ImportCsvPage from '../index.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/composables/useUser');

const { proceed$ } = createTranslator(Init.name, Init.$trs);
const { import$, success$, forceLogoutWarning$ } = createTranslator(Preview.name, Preview.$trs);
const taskUrl = '/kolibri:core:task_list';
const currentUserId = 'current-user-id';
const validation = {
  id: 'validate',
  type: TaskTypes.IMPORTUSERSFROMCSV,
  status: TaskStatuses.QUEUED,
  kwargs: { dryrun: true, userid: currentUserId },
  extra_metadata: {},
};
const savingTask = {
  ...validation,
  id: 'save',
  kwargs: { ...validation.kwargs, dryrun: false },
};
const otherAdminsTask = {
  ...savingTask,
  id: 'other',
  kwargs: { ...savingTask.kwargs, userid: 'other-user-id' },
};
const report = {
  filename: 'users.csv',
  users: { created: 1, updated: 0, deleted: 0 },
  classes: { created: 0, updated: 0, cleared: 0 },
  per_line_errors: [],
  overall_error: [],
};
const logout = jest.fn();
const postTask = jest.fn();
const listTasks = jest.fn();

async function renderPage() {
  jest.useFakeTimers();
  const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
  const router = new VueRouter({
    routes: [
      { path: '/data', name: PageNames.DATA_EXPORT_PAGE },
      { path: '/data/import', name: PageNames.IMPORT_CSV_PAGE },
    ],
  });
  await router.push({ name: PageNames.IMPORT_CSV_PAGE });
  render(ImportCsvPage, { store: makeStore(), router });
  await jest.advanceTimersByTimeAsync(0);
  return user;
}

async function reachPreview(user, file, metadata = {}) {
  await user.upload(screen.getByLabelText(proceed$()), file);
  postTask.mockResolvedValueOnce({ data: validation });
  await user.click(screen.getByRole('button', { name: coreStrings.continueAction$() }));
  listTasks.mockResolvedValueOnce({
    data: [
      {
        ...validation,
        status: TaskStatuses.COMPLETED,
        extra_metadata: { ...report, ...metadata },
      },
    ],
  });
  await jest.advanceTimersByTimeAsync(1000);
}

async function renderPreview({ removesOwnAdminRole }) {
  const user = await renderPage();
  await reachPreview(user, new File(['USERNAME'], 'users.csv', { type: 'text/csv' }), {
    removes_own_admin_role: removesOwnAdminRole,
  });
  return user;
}

async function startImport({ removesOwnAdminRole }) {
  const user = await renderPreview({ removesOwnAdminRole });
  postTask.mockResolvedValueOnce({ data: savingTask });
  listTasks.mockResolvedValue({ data: [savingTask] });
  await user.click(screen.getByRole('button', { name: import$() }));
  await jest.advanceTimersByTimeAsync(1000);
}

describe('ImportCsvPage', () => {
  beforeEach(() => {
    urls.__echoUrls();
    logout.mockReset();
    useUser.mockImplementation(() => useUserMock({ logout, currentUserId }));
    postTask.mockReset();
    listTasks.mockReset().mockResolvedValue({ data: [] });
    client.mockReset().mockImplementation(async ({ method = 'GET', url, data }) => {
      if (method === 'POST' && url === taskUrl) {
        return postTask(data);
      }
      if (method === 'GET' && url === taskUrl) {
        return listTasks();
      }
      if (method === 'POST' && /^\/kolibri:core:task_clear\/[^/]+$/.test(url)) {
        return { data: [] };
      }
      throw new Error(`Unexpected request: ${method} ${url}`);
    });
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('announces a failed Continue and previews the same file once the server recovers', async () => {
    const user = await renderPage();
    const status = screen.getByTestId('import-start-status');
    expect(status).toHaveAttribute('aria-live', 'polite');
    expect(status).toBeEmptyDOMElement();
    const file = new File(['USERNAME'], 'users.csv', { type: 'text/csv' });
    await user.upload(screen.getByLabelText(proceed$()), file);
    postTask.mockRejectedValueOnce({ response: { status: 503 } });
    const next = screen.getByRole('button', { name: coreStrings.continueAction$() });
    await user.click(next);
    await jest.advanceTimersByTimeAsync(0);
    expect(status).toHaveTextContent(coreStrings.defaultErrorMessage$());
    expect(next).toBeEnabled();

    await reachPreview(user, file);
    expect(postTask).toHaveBeenLastCalledWith(expect.objectContaining({ csvfile: file }));
    expect(screen.getByRole('button', { name: import$() })).toBeEnabled();
    expect(status).toBeEmptyDOMElement();
  });

  it('announces a failed Import and starts the import when clicked again', async () => {
    const user = await renderPage();
    await reachPreview(user, new File(['USERNAME'], 'users.csv', { type: 'text/csv' }));
    const status = screen.getByTestId('import-start-status');
    postTask.mockRejectedValueOnce({ response: { status: 503 } });
    const importButton = screen.getByRole('button', { name: import$() });
    await user.click(importButton);
    await jest.advanceTimersByTimeAsync(0);
    expect(status).toHaveTextContent(coreStrings.defaultErrorMessage$());
    expect(importButton).toBeEnabled();

    postTask.mockResolvedValueOnce({ data: savingTask });
    await user.click(importButton);
    expect(postTask).toHaveBeenLastCalledWith(
      expect.objectContaining({ dryrun: false, csvfilename: 'users.csv' }),
    );
    expect(screen.queryByRole('button', { name: import$() })).not.toBeInTheDocument();
    expect(status).toBeEmptyDOMElement();
  });

  it.each([true, false])(
    'warns of the logout only if the import removes the admin role of the user: %s',
    async removesOwnAdminRole => {
      await renderPreview({ removesOwnAdminRole });

      expect(screen.queryAllByText(forceLogoutWarning$())).toHaveLength(
        removesOwnAdminRole ? 1 : 0,
      );
    },
  );

  it.each([
    ['leaves the task list', []],
    ['completes', [{ ...savingTask, status: TaskStatuses.COMPLETED }]],
  ])('logs a demoted admin out once when the saving task %s', async (_, tasks) => {
    await startImport({ removesOwnAdminRole: true });
    expect(logout).not.toHaveBeenCalled();

    listTasks.mockResolvedValue({ data: tasks });
    await jest.advanceTimersByTimeAsync(3000);

    expect(logout).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['logs out the admin it demotes', currentUserId, 1],
    ['does not log out another admin', 'other-user-id', 0],
  ])('after a reload during the save, %s', async (_, userid, logouts) => {
    const task = { ...savingTask, kwargs: { dryrun: false, userid } };
    listTasks.mockResolvedValue({ data: [task] });
    await renderPage();
    listTasks.mockResolvedValue({
      data: [
        {
          ...task,
          status: TaskStatuses.RUNNING,
          extra_metadata: { removes_own_admin_role: true },
        },
      ],
    });
    await jest.advanceTimersByTimeAsync(1000);
    expect(logout).not.toHaveBeenCalled();

    listTasks.mockResolvedValue({ data: [] });
    await jest.advanceTimersByTimeAsync(3000);

    expect(logout).toHaveBeenCalledTimes(logouts);
  });

  it("shows the result of another admin's import adopted from the user's own preview", async () => {
    await renderPreview({ removesOwnAdminRole: true });

    listTasks.mockResolvedValue({ data: [otherAdminsTask] });
    await jest.advanceTimersByTimeAsync(1000);
    listTasks.mockResolvedValue({
      data: [{ ...otherAdminsTask, status: TaskStatuses.COMPLETED, extra_metadata: report }],
    });
    await jest.advanceTimersByTimeAsync(2000);

    expect(logout).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(success$());
  });

  it.each([
    ["another admin's preview", 'other-user-id', true],
    ["the user's own preview of another file", currentUserId, false],
  ])('stops warning of the logout when it adopts %s', async (_, userid, removesOwnAdminRole) => {
    await renderPreview({ removesOwnAdminRole: true });
    expect(screen.getByText(forceLogoutWarning$())).toBeInTheDocument();

    const task = { ...validation, id: 'other', kwargs: { dryrun: true, userid } };
    listTasks.mockResolvedValue({ data: [task] });
    await jest.advanceTimersByTimeAsync(1000);
    listTasks.mockResolvedValue({
      data: [
        {
          ...task,
          status: TaskStatuses.COMPLETED,
          extra_metadata: { ...report, removes_own_admin_role: removesOwnAdminRole },
        },
      ],
    });
    await jest.advanceTimersByTimeAsync(1000);

    expect(screen.getByRole('button', { name: import$() })).toBeInTheDocument();
    expect(screen.queryByText(forceLogoutWarning$())).not.toBeInTheDocument();
  });

  it('does not log out when the saving task of a user keeping access leaves the list', async () => {
    await startImport({ removesOwnAdminRole: false });

    listTasks.mockResolvedValue({ data: [] });
    await jest.advanceTimersByTimeAsync(3000);

    expect(logout).not.toHaveBeenCalled();
  });

  it('shows the error and does not log out when the saving task fails', async () => {
    await startImport({ removesOwnAdminRole: true });

    const message = 'File errors';
    listTasks.mockResolvedValue({
      data: [
        {
          ...savingTask,
          status: TaskStatuses.FAILED,
          extra_metadata: { overall_error: [message] },
        },
      ],
    });
    await jest.advanceTimersByTimeAsync(1000);

    expect(screen.getByRole('listitem')).toHaveTextContent(message);
    expect(logout).not.toHaveBeenCalled();
  });

  it('ignores a task list requested before the saving task started', async () => {
    const user = await renderPreview({ removesOwnAdminRole: true });
    let resolveStaleList;
    listTasks.mockReturnValueOnce(
      new Promise(resolve => {
        resolveStaleList = resolve;
      }),
    );
    await jest.advanceTimersByTimeAsync(1000);
    listTasks.mockResolvedValue({ data: [savingTask] });
    postTask.mockResolvedValueOnce({ data: savingTask });
    await user.click(screen.getByRole('button', { name: import$() }));

    resolveStaleList({ data: [otherAdminsTask] });
    await jest.advanceTimersByTimeAsync(0);
    expect(logout).not.toHaveBeenCalled();

    listTasks.mockResolvedValue({ data: [] });
    await jest.advanceTimersByTimeAsync(1000);
    expect(logout).toHaveBeenCalledTimes(1);
  });
});
