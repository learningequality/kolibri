import VueRouter from 'vue-router';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/vue';
import { selectKSelectOption } from 'testUtils'; // eslint-disable-line
import { get } from '@vueuse/core';
import { ref } from 'vue';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import TaskResource from 'kolibri/apiResources/TaskResource';
import { now } from 'kolibri/utils/serverClock';
import useSnackbar, { useSnackbarMock } from 'kolibri/composables/useSnackbar'; // eslint-disable-line
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import EditDeviceSyncSchedule from '../EditDeviceSyncSchedule';
import { oneHour, oneWeek } from '../constants';

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: {
    retrieve: jest.fn(),
  },
}));

jest.mock('kolibri/apiResources/TaskResource', () => ({
  list: jest.fn(),
  startTask: jest.fn(),
  update: jest.fn(),
  delete: jest.fn(),
}));

jest.mock('kolibri/utils/serverClock', () => ({
  now: jest.fn(),
}));

jest.mock('kolibri/composables/useSnackbar');

const facilityId = 'facility-1';
const deviceId = 'device-1';
const goBackRoute = { name: 'manage-sync-schedule' };

const {
  checkboxLabel$,
  day$,
  everyHour$,
  everyWeek$,
  frequency$,
  removeDeviceLabel$,
  taskFailed$,
  time$,
  $formatDate,
  $formatTime,
} = createTranslator(EditDeviceSyncSchedule.name, EditDeviceSyncSchedule.$trs);

const weekdayLabel = value => $formatDate(new Date(1981, 0, 4 + value), { weekday: 'long' });
const timeLabel = (hours, minutes) => $formatTime(new Date(1981, 0, 4, hours, minutes));

const weeklyScheduleCases = [
  {
    currentDate: new Date(1981, 0, 7, 8, 45),
    targetDay: weekdayLabel(3),
    targetHour: 8,
    targetMinute: 30,
    expected: new Date(1981, 0, 14, 8, 30),
  },
  {
    currentDate: new Date(1981, 0, 7, 8, 15),
    targetDay: weekdayLabel(3),
    targetHour: 8,
    targetMinute: 30,
    expected: new Date(1981, 0, 7, 8, 30),
  },
  {
    currentDate: new Date(1981, 0, 7, 8, 15),
    targetDay: weekdayLabel(6),
    targetHour: 23,
    targetMinute: 0,
    expected: new Date(1981, 0, 10, 23, 0),
  },
  {
    currentDate: new Date(1981, 0, 10, 23, 45),
    targetDay: weekdayLabel(3),
    targetHour: 0,
    targetMinute: 0,
    expected: new Date(1981, 0, 14, 0, 0),
  },
];

const device = {
  id: deviceId,
  device_name: 'Test device',
  nickname: 'Test device',
  base_url: 'http://localhost:8000',
};

function renderComponent(tasks = []) {
  TaskResource.list.mockResolvedValue(tasks);
  const router = new VueRouter({
    mode: 'abstract',
    routes: [
      {
        path: '/',
        component: { render: h => h('div') },
      },
      {
        name: 'manage-sync-schedule',
        path: '/manage-sync-schedule',
        component: { render: h => h('div') },
      },
    ],
  });

  const result = render(EditDeviceSyncSchedule, {
    props: {
      facilityId,
      deviceId,
      goBackRoute,
    },
    routes: router,
  });
  return { ...result, router };
}

function createScheduleTask(overrides = {}) {
  return {
    id: 'schedule-1',
    facility_id: facilityId,
    type: TaskTypes.SYNCPEERFULL,
    extra_metadata: { device_id: deviceId },
    scheduled_datetime: new Date(2026, 11, 13, 10, 30).toISOString(),
    repeat_interval: oneWeek,
    repeat: null,
    retry_interval: 300,
    status: TaskStatuses.QUEUED,
    ...overrides,
  };
}

describe('EditDeviceSyncSchedule', () => {
  beforeEach(() => {
    jest.clearAllMocks();

    now.mockReturnValue(new Date(2026, 11, 11, 9, 0));
    NetworkLocationResource.retrieve.mockResolvedValue(device);
    TaskResource.list.mockResolvedValue([]);
    TaskResource.startTask.mockResolvedValue({});
    TaskResource.update.mockResolvedValue({});
    TaskResource.delete.mockResolvedValue({});
  });

  it('disables saving until a frequency is selected', async () => {
    renderComponent();

    await screen.findByText(device.device_name);
    expect(screen.getByRole('button', { name: coreStrings.saveAction$() })).toBeDisabled();
  });

  it('does not require a day or time for an hourly schedule', async () => {
    renderComponent();

    await screen.findByText(device.device_name);
    await selectKSelectOption(frequency$(), everyHour$());

    expect(screen.getByRole('button', { name: coreStrings.saveAction$() })).toBeEnabled();
    expect(screen.queryByTestId('schedule-day-select')).not.toBeInTheDocument();
    expect(screen.queryByTestId('schedule-time-select')).not.toBeInTheDocument();
  });

  it('requires a day and time for a weekly schedule', async () => {
    renderComponent();

    await screen.findByText(device.device_name);
    await selectKSelectOption(frequency$(), everyWeek$());

    expect(screen.getByTestId('schedule-day-select')).toBeInTheDocument();
    expect(screen.getByTestId('schedule-time-select')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: coreStrings.saveAction$() })).toBeDisabled();

    await selectKSelectOption(day$(), weekdayLabel(6));

    expect(screen.getByRole('button', { name: coreStrings.saveAction$() })).toBeDisabled();

    await selectKSelectOption(time$(), timeLabel(10, 0));

    expect(screen.getByRole('button', { name: coreStrings.saveAction$() })).toBeEnabled();
  });

  it('creates a schedule with the selected frequency and device', async () => {
    renderComponent();

    await screen.findByText(device.device_name);
    await selectKSelectOption(frequency$(), everyHour$());

    await fireEvent.click(screen.getByRole('button', { name: coreStrings.saveAction$() }));

    await waitFor(() => {
      expect(TaskResource.startTask).toHaveBeenCalledWith(
        expect.objectContaining({
          type: TaskTypes.SYNCPEERFULL,
          facility: facilityId,
          device_id: deviceId,
          baseurl: device.base_url,
          enqueue_args: expect.objectContaining({
            repeat_interval: oneHour,
            repeat: null,
            retry_interval: null,
            max_retries: null,
          }),
        }),
      );
    });
  });

  it('includes retry settings when retry is enabled', async () => {
    renderComponent();

    await screen.findByText(device.device_name);
    await selectKSelectOption(frequency$(), everyHour$());

    await fireEvent.click(
      screen.getByRole('checkbox', {
        name: checkboxLabel$(),
      }),
    );

    await fireEvent.click(screen.getByRole('button', { name: coreStrings.saveAction$() }));

    await waitFor(() => {
      expect(TaskResource.startTask).toHaveBeenCalledWith(
        expect.objectContaining({
          enqueue_args: expect.objectContaining({
            repeat_interval: oneHour,
            retry_interval: 300,
            max_retries: 5,
          }),
        }),
      );
    });
  });

  it('shows an error notification when saving a schedule fails', async () => {
    const snackbar = {
      snackbarOptions: ref({ text: '' }),
    };
    useSnackbar.mockImplementation(() => useSnackbarMock(snackbar));
    TaskResource.startTask.mockRejectedValue(new Error('Task failed'));

    renderComponent();
    await screen.findByText(device.device_name);
    await selectKSelectOption(frequency$(), everyHour$());
    await fireEvent.click(screen.getByRole('button', { name: coreStrings.saveAction$() }));

    await waitFor(() => {
      expect(get(snackbar.snackbarOptions).text).toBe(taskFailed$());
    });
  });

  it('shows an error notification when updating a schedule fails', async () => {
    const snackbar = {
      snackbarOptions: ref({ text: '' }),
    };
    useSnackbar.mockImplementation(() => useSnackbarMock(snackbar));
    const task = createScheduleTask();
    TaskResource.update.mockRejectedValue(new Error('Task update failed'));
    renderComponent([task]);

    await waitFor(() => {
      expect(screen.getByTestId('schedule-frequency-select')).toHaveTextContent(everyWeek$());
    });
    await selectKSelectOption(time$(), timeLabel(11, 0));
    await fireEvent.click(screen.getByRole('button', { name: coreStrings.saveAction$() }));

    await waitFor(() => {
      expect(get(snackbar.snackbarOptions).text).toBe(taskFailed$());
    });
  });

  it('loads the existing schedule selections and retry setting', async () => {
    const task = createScheduleTask();
    renderComponent([task]);

    await waitFor(() => {
      expect(screen.getByTestId('schedule-frequency-select')).toHaveTextContent(everyWeek$());
      expect(screen.getByTestId('schedule-day-select')).toHaveTextContent(weekdayLabel(0));
      expect(screen.getByTestId('schedule-time-select')).toHaveTextContent(timeLabel(10, 30));
    });

    expect(
      screen.getByRole('checkbox', {
        name: checkboxLabel$(),
      }),
    ).toBeChecked();
  });

  it('updates an existing schedule with the selected time and retry settings', async () => {
    const task = createScheduleTask();
    const { router } = renderComponent([task]);

    await waitFor(() => {
      expect(screen.getByTestId('schedule-frequency-select')).toHaveTextContent(everyWeek$());
    });
    await selectKSelectOption(time$(), timeLabel(11, 0));
    await fireEvent.click(screen.getByRole('button', { name: coreStrings.saveAction$() }));

    await waitFor(() => {
      expect(TaskResource.update).toHaveBeenCalledWith(task.id, {
        enqueue_args: {
          enqueue_at: new Date(2026, 11, 13, 11, 0).toISOString(),
          repeat_interval: oneWeek,
          repeat: null,
          retry_interval: 300,
          max_retries: 5,
        },
      });
    });
    expect(TaskResource.startTask).not.toHaveBeenCalled();
    expect(router.currentRoute.name).toBe(goBackRoute.name);
  });

  it('removes an existing schedule after confirmation', async () => {
    const task = createScheduleTask();
    const { router } = renderComponent([task]);

    await waitFor(() => {
      expect(screen.getByTestId('schedule-frequency-select')).toHaveTextContent(everyWeek$());
    });
    await fireEvent.click(screen.getByRole('button', { name: removeDeviceLabel$() }));

    const dialog = await screen.findByRole('dialog');
    await fireEvent.click(
      within(dialog).getByRole('button', { name: coreStrings.removeAction$() }),
    );

    await waitFor(() => {
      expect(TaskResource.delete).toHaveBeenCalledTimes(1);
      expect(TaskResource.delete).toHaveBeenCalledWith(task.id);
      expect(router.currentRoute.name).toBe(goBackRoute.name);
    });
  });

  it('disables saving while the existing sync task is running', async () => {
    renderComponent([createScheduleTask({ status: TaskStatuses.RUNNING })]);

    await waitFor(() => {
      expect(screen.getByTestId('schedule-frequency-select')).toHaveTextContent(everyWeek$());
    });

    expect(screen.getByRole('button', { name: coreStrings.saveAction$() })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: checkboxLabel$() })).toBeDisabled();
  });

  it.each(weeklyScheduleCases)(
    'schedules weekday $targetDay at $targetHour:$targetMinute from $currentDate',
    async ({ currentDate, targetDay, targetHour, targetMinute, expected }) => {
      now.mockReturnValue(currentDate);
      renderComponent();

      await screen.findByText(device.device_name);
      await selectKSelectOption(frequency$(), everyWeek$());
      await selectKSelectOption(day$(), targetDay);
      await selectKSelectOption(time$(), timeLabel(targetHour, targetMinute));
      await fireEvent.click(screen.getByRole('button', { name: coreStrings.saveAction$() }));

      await waitFor(() => {
        expect(TaskResource.startTask).toHaveBeenCalledWith(
          expect.objectContaining({
            enqueue_args: expect.objectContaining({
              repeat_interval: oneWeek,
              enqueue_at: expected.toISOString(),
            }),
          }),
        );
      });
    },
  );
});
