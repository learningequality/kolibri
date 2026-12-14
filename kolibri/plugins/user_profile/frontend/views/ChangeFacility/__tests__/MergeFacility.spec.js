import { fireEvent, render, screen } from '@testing-library/vue';
import TaskResource from 'kolibri/apiResources/TaskResource';
import { TaskStatuses } from 'kolibri-common/utils/syncTaskUtils';
import { createTranslator } from 'kolibri/utils/i18n';
import redirectBrowser from 'kolibri/utils/redirectBrowser';
import client from 'kolibri/client';
import { PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING } from 'kolibri-common/constants/Auth';
import MergeFacility, { pageTitleStrings } from '../MergeFacility';

const sendMachineEvent = jest.fn();
jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/utils/redirectBrowser');
jest.mock('kolibri/apiResources/TaskResource', () => ({
  retrieve: jest.fn(),
  list: jest.fn(),
  startTask: jest.fn(),
  clear: jest.fn(),
  restart: jest.fn(),
}));

const TARGET_FACILITY_NAME = 'Test Facility';
const TARGET_FACILITY_URL = 'http://url1';
const { documentTitle$ } = pageTitleStrings;
const { success$ } = createTranslator(MergeFacility.name, MergeFacility.$trs);

function renderComponent({
  taskId = 'task_1',
  targetFacility = { id: 'facility_id1', name: TARGET_FACILITY_NAME, url: TARGET_FACILITY_URL },
  targetAccount = { id: 'target-user-id', username: 'test2' },
} = {}) {
  return render(MergeFacility, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
        state: { value: 'syncChangeFacility' },
      },
      state: {
        targetFacility,
        value: {
          targetFacility,
          fullname: 'Test User 1',
          username: 'test1',
          userId: 'local-user-id',
          targetAccount,
          taskId,
        },
      },
    },
  });
}

async function flushUi() {
  await global.flushPromises();
  await global.flushPromises();
}

const task = {
  id: 'task_1',
  type: 'kolibri.plugins.user_profile.tasks.mergeuser',
  status: TaskStatuses.PENDING,
  percentage: 0,
  facility_id: 'facility_id1',
  extra_metadata: {
    facility_name: 'Test Facility',
    remote_user_pk: 'remote-user-id',
    username: 'test2',
  },
};
const incompleteTask = { ...task, status: TaskStatuses.PENDING };
const completedTask = { ...task, status: TaskStatuses.COMPLETED };
const failedTask = { ...task, status: TaskStatuses.FAILED };
const partiallyMergedTask = {
  ...failedTask,
  extra_metadata: { ...task.extra_metadata, remote_user_verified: true },
};

describe(`ChangeFacility/ConfirmMerge`, () => {
  let setTimeoutSpy;

  beforeEach(() => {
    jest.clearAllMocks();
    sessionStorage.clear();
    TaskResource.retrieve.mockResolvedValue(task);
    setTimeoutSpy = jest.spyOn(global, 'setTimeout').mockImplementation(() => 0);
  });

  afterEach(() => {
    setTimeoutSpy.mockRestore();
  });

  it(`smoke test`, () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: documentTitle$() })).toBeInTheDocument();
  });

  it(`finish button does not appear if the task is not completed`, async () => {
    TaskResource.retrieve.mockResolvedValue(incompleteTask);

    renderComponent();
    await flushUi();
    expect(screen.queryByTestId('finishButton')).not.toBeInTheDocument();
  });

  it(`when the task is completed, finish button appears`, async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);

    renderComponent();
    await flushUi();
    expect(screen.getByTestId('finishButton')).toBeInTheDocument();
    expect(screen.getByTestId('completedMessage')).toHaveTextContent(
      success$({ target_facility: TARGET_FACILITY_NAME }),
    );
  });

  it(`names the task's facility in the completed message`, async () => {
    TaskResource.retrieve.mockResolvedValue({
      ...completedTask,
      extra_metadata: { ...task.extra_metadata, facility_name: 'Other Facility' },
    });
    renderComponent();
    await flushUi();
    expect(screen.getByTestId('completedMessage')).toHaveTextContent(
      success$({ target_facility: 'Other Facility' }),
    );
  });

  it(`logs in as the task's remote user on finish`, async () => {
    TaskResource.retrieve.mockResolvedValue({
      ...completedTask,
      extra_metadata: { ...task.extra_metadata, token: 'token' },
    });
    client.mockResolvedValue({ data: { picture_password: null } });
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(client).toHaveBeenCalledWith(
      expect.objectContaining({ data: { pk: 'remote-user-id', token: 'token' } }),
    );
  });

  it(`clicking finish button sends the finish event to the state machine`, async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);
    client.mockResolvedValue({ data: { picture_password: null } });
    renderComponent();

    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'FINISH',
    });
    expect(client).toHaveBeenCalled();
    expect(redirectBrowser).toHaveBeenCalledTimes(1);
  });

  it('stores picture password in sessionStorage and redirects when picture password is assigned', async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);
    client.mockResolvedValue({ data: { picture_password: '3.7.12' } });
    renderComponent({
      targetFacility: {
        id: 'facility_id1',
        name: TARGET_FACILITY_NAME,
        url: TARGET_FACILITY_URL,
        picture_password_settings: { icon_style: 'colorful', show_icon_text: true },
      },
    });
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();

    expect(redirectBrowser).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING)).toBe('true');
  });

  // Previously (before the picture-password fix) this case did NOT set the flag — that was the bug.
  // The facility has picture_password_settings but the user's picture_password hasn't synced yet;
  // the flag must stay set so the modal can appear after the next sync.
  it('stores picture password pending in sessionStorage when picture passwords are enabled but not yet synced', async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);
    client.mockResolvedValue({ data: { picture_password: null } });
    renderComponent({
      targetFacility: {
        id: 'facility_id1',
        name: TARGET_FACILITY_NAME,
        url: TARGET_FACILITY_URL,
        picture_password_settings: { icon_style: 'colorful', show_icon_text: true },
      },
    });
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(redirectBrowser).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING)).toBe('true');
  });

  it('redirects without storing in sessionStorage when picture password is null and picture passwords are not enabled', async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);
    client.mockResolvedValue({ data: { picture_password: null } });
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(redirectBrowser).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING)).not.toBe('true');
  });

  it(`resumes an existing merge task for the current user`, async () => {
    TaskResource.list.mockResolvedValue([{ ...task, args: ['sync', 'local-user-id'] }]);
    renderComponent({ taskId: null });
    await flushUi();
    expect(TaskResource.startTask).not.toHaveBeenCalled();
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'SETTASKID',
      value: { task_id: task.id },
    });
  });

  it(`ignores an existing merge task for another user`, async () => {
    TaskResource.list.mockResolvedValue([{ ...task, args: ['sync', 'other-user-id'] }]);
    TaskResource.startTask.mockResolvedValue({ ...task, id: 'task_2' });
    renderComponent({ taskId: null });
    await flushUi();
    expect(TaskResource.startTask).toHaveBeenCalledWith(
      expect.objectContaining({ local_user_id: 'local-user-id' }),
    );
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'SETTASKID',
      value: { task_id: 'task_2' },
    });
    expect(sendMachineEvent).not.toHaveBeenCalledWith({
      type: 'SETTASKID',
      value: { task_id: task.id },
    });
  });

  it(`clears a failed merge task for another target account and starts a new one`, async () => {
    TaskResource.list.mockResolvedValue([
      {
        ...failedTask,
        clearable: true,
        args: ['sync', 'local-user-id'],
        extra_metadata: { ...task.extra_metadata, username: 'other-account' },
      },
    ]);
    TaskResource.startTask.mockResolvedValue({ ...task, id: 'task_2' });
    renderComponent({ taskId: null });
    await flushUi();
    expect(TaskResource.clear).toHaveBeenCalledWith(task.id);
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'SETTASKID',
      value: { task_id: 'task_2' },
    });
  });

  it(`resumes a running merge task for another target account`, async () => {
    TaskResource.list.mockResolvedValue([
      {
        ...incompleteTask,
        clearable: false,
        args: ['sync', 'local-user-id'],
        extra_metadata: { ...task.extra_metadata, username: 'other-account' },
      },
    ]);
    renderComponent({ taskId: null });
    await flushUi();
    expect(TaskResource.clear).not.toHaveBeenCalled();
    expect(TaskResource.startTask).not.toHaveBeenCalled();
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'SETTASKID',
      value: { task_id: task.id },
    });
  });

  it(`sends the task error event when restarting on retry fails`, async () => {
    TaskResource.retrieve.mockResolvedValue(partiallyMergedTask);
    TaskResource.restart.mockRejectedValue({ response: { status: 400 } });
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('retryButton'));
    await flushUi();
    expect(sendMachineEvent).toHaveBeenCalledWith('TASKERROR');
  });

  it(`leaves clearing the task to the token login on finish`, async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);
    client.mockResolvedValue({ data: { picture_password: null } });
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(client).toHaveBeenCalled();
    expect(TaskResource.clear).not.toHaveBeenCalled();
  });

  it(`logs in with the last token seen when the task becomes unreadable`, async () => {
    const TOKEN = 'creation-token';
    TaskResource.retrieve
      .mockResolvedValueOnce({
        ...incompleteTask,
        extra_metadata: { ...task.extra_metadata, token: TOKEN },
      })
      .mockRejectedValueOnce({ response: { status: 403 } });
    setTimeoutSpy.mockImplementationOnce(callback => {
      callback();
      return 0;
    });
    client.mockResolvedValue({ data: { picture_password: null } });
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(client).toHaveBeenCalledWith(
      expect.objectContaining({ data: { pk: 'remote-user-id', token: TOKEN } }),
    );
  });

  it(`redirects to sign in when the token login fails`, async () => {
    TaskResource.retrieve.mockResolvedValue(completedTask);
    client.mockRejectedValue({ response: { status: 401 } });
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('finishButton'));
    await flushUi();
    expect(redirectBrowser).toHaveBeenCalledTimes(1);
  });

  it(`returns to the start when retrying a failed task without the remote user`, async () => {
    TaskResource.retrieve.mockResolvedValue(failedTask);
    renderComponent();
    await flushUi();
    await fireEvent.click(screen.getByTestId('retryButton'));
    await flushUi();
    expect(TaskResource.restart).not.toHaveBeenCalled();
    expect(TaskResource.clear).toHaveBeenCalledWith(task.id);
    expect(sendMachineEvent).toHaveBeenCalledWith('TASKERROR');
  });

  it(`restarts a failed task that imported the remote user on retry`, async () => {
    TaskResource.retrieve
      .mockResolvedValueOnce(partiallyMergedTask)
      .mockResolvedValue(incompleteTask);
    TaskResource.restart.mockResolvedValue(incompleteTask);
    renderComponent();
    await flushUi();
    expect(TaskResource.clear).not.toHaveBeenCalled();
    await fireEvent.click(screen.getByTestId('retryButton'));
    await flushUi();
    expect(TaskResource.restart).toHaveBeenCalledWith(task.id);
    expect(TaskResource.clear).not.toHaveBeenCalled();
    expect(TaskResource.startTask).not.toHaveBeenCalled();
    expect(sendMachineEvent).not.toHaveBeenCalledWith('TASKERROR');
    expect(screen.queryByTestId('retryButton')).not.toBeInTheDocument();
  });

  it(`clicking retry button sends the task error event to the state machine`, async () => {
    TaskResource.list.mockResolvedValue([]);
    TaskResource.startTask.mockRejectedValue({
      response: { status: 400, data: [{ metadata: { message: 'USERNAME_ALREADY_EXISTS' } }] },
    });
    client.mockResolvedValue({});
    renderComponent({ taskId: null });
    await flushUi();
    await fireEvent.click(screen.getByTestId('retryButton'));
    expect(sendMachineEvent).toHaveBeenCalledWith('TASKERROR');
  });
});
