import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import makeStore from '../../../__tests__/utils/makeStore';
import { PageNames } from '../../../constants';
import Init from '../Init';
import Preview from '../Preview';
import ImportCsvPage from '../index.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');

const { proceed$ } = createTranslator(Init.name, Init.$trs);
const { import$ } = createTranslator(Preview.name, Preview.$trs);
const taskUrl = '/kolibri:core:task_list';
const validation = {
  id: 'validate',
  type: TaskTypes.IMPORTUSERSFROMCSV,
  status: TaskStatuses.QUEUED,
  kwargs: { dryrun: true },
};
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

async function reachPreview(user, file) {
  await user.upload(screen.getByLabelText(proceed$()), file);
  postTask.mockResolvedValueOnce({ data: validation });
  await user.click(screen.getByRole('button', { name: coreStrings.continueAction$() }));
  listTasks.mockResolvedValueOnce({
    data: [
      {
        ...validation,
        status: TaskStatuses.COMPLETED,
        extra_metadata: {
          filename: 'users.csv',
          users: { created: 1, updated: 0, deleted: 0 },
          classes: { created: 0, updated: 0, cleared: 0 },
          per_line_errors: [],
          overall_error: [],
        },
      },
    ],
  });
  await jest.advanceTimersByTimeAsync(1000);
}

async function failThenAdopt(user, button, task) {
  const status = screen.getByTestId('import-start-status');
  postTask.mockRejectedValueOnce({ response: { status: 503 } });
  await user.click(button);
  await jest.advanceTimersByTimeAsync(0);
  expect(status).toHaveTextContent(coreStrings.defaultErrorMessage$());

  listTasks.mockResolvedValueOnce({ data: [{ ...task, status: TaskStatuses.RUNNING }] });
  await jest.advanceTimersByTimeAsync(1000);
  expect(button).not.toBeInTheDocument();
  expect(status).toBeEmptyDOMElement();
}

async function failTwice(user, button) {
  const status = screen.getByTestId('import-start-status');
  postTask.mockRejectedValueOnce({ response: { status: 503 } });
  await user.click(button);
  await jest.advanceTimersByTimeAsync(0);
  expect(status).toHaveTextContent(coreStrings.defaultErrorMessage$());

  let rejectRetry;
  postTask.mockReturnValueOnce(
    new Promise((_, reject) => {
      rejectRetry = reject;
    }),
  );
  await user.click(button);
  expect(status).toBeEmptyDOMElement();
  rejectRetry({ response: { status: 503 } });
  await jest.advanceTimersByTimeAsync(0);
  expect(status).toHaveTextContent(coreStrings.defaultErrorMessage$());
}

describe('ImportCsvPage', () => {
  beforeEach(() => {
    urls.__echoUrls();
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

    postTask.mockResolvedValueOnce({
      data: { ...validation, id: 'save', kwargs: { dryrun: false } },
    });
    await user.click(importButton);
    expect(postTask).toHaveBeenLastCalledWith(
      expect.objectContaining({ dryrun: false, csvfilename: 'users.csv' }),
    );
    expect(screen.queryByRole('button', { name: import$() })).not.toBeInTheDocument();
    expect(status).toBeEmptyDOMElement();
  });

  it('announces a second consecutive failed Continue', async () => {
    const user = await renderPage();
    const file = new File(['USERNAME'], 'users.csv', { type: 'text/csv' });
    await user.upload(screen.getByLabelText(proceed$()), file);
    await failTwice(user, screen.getByRole('button', { name: coreStrings.continueAction$() }));
  });

  it('announces a second consecutive failed Import', async () => {
    const user = await renderPage();
    await reachPreview(user, new File(['USERNAME'], 'users.csv', { type: 'text/csv' }));
    await failTwice(user, screen.getByRole('button', { name: import$() }));
  });

  it('clears the failed Continue when polling finds the validation running', async () => {
    const user = await renderPage();
    const file = new File(['USERNAME'], 'users.csv', { type: 'text/csv' });
    await user.upload(screen.getByLabelText(proceed$()), file);
    const next = screen.getByRole('button', { name: coreStrings.continueAction$() });
    await failThenAdopt(user, next, validation);
  });

  it('clears the failed Import when polling finds the import running', async () => {
    const user = await renderPage();
    await reachPreview(user, new File(['USERNAME'], 'users.csv', { type: 'text/csv' }));
    const importButton = screen.getByRole('button', { name: import$() });
    await failThenAdopt(user, importButton, {
      ...validation,
      id: 'save',
      kwargs: { dryrun: false },
    });
  });
});
