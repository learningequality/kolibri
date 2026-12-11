import VueRouter from 'vue-router';
import { render, screen, fireEvent, waitFor } from '@testing-library/vue';
import { selectKSelectOption } from 'testUtils';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import TaskResource from 'kolibri/apiResources/TaskResource';
import { now } from 'kolibri/utils/serverClock';
import EditDeviceSyncSchedule from '../EditDeviceSyncSchedule';
import { oneHour, oneWeek } from '../constants';
import { TaskTypes } from 'kolibri-common/utils/syncTaskUtils';

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: {
    retrieve: jest.fn(),
  },
}));

jest.mock('kolibri/apiResources/TaskResource', () => ({
  list: jest.fn(),
  startTask: jest.fn(),
  update: jest.fn(),
}));

jest.mock('kolibri/utils/serverClock', () => ({
  now: jest.fn(),
}));

const facilityId = 'facility-1';
const deviceId = 'device-1';
const goBackRoute = { name: 'manage-sync-schedule' };

const days = [0, 3, 6]; // Sunday, Wednesday, Saturday
const hours = [0, 8, 23];
const dayNames = ['Sunday', 'Wednesday', 'Saturday'];
const timeLabels = {
  0: ['12:00 AM', '12:30 AM'],
  8: ['8:00 AM', '8:30 AM'],
  23: ['11:00 PM', '11:30 PM'],
};

const weeklyScheduleCases = [];
for (const currentDay of days) {
  for (const currentHour of hours) {
    for (const currentMinute of [15, 45]) {
      const currentDate = new Date(1981, 0, 4 + currentDay, currentHour, currentMinute);
      for (const targetDay of days) {
        for (const targetHour of hours) {
          for (const targetMinute of [0, 30]) {
            const expected = new Date(
              1981,
              0,
              4 + currentDay,
              targetHour,
              targetMinute,
            );
            if (targetDay === currentDay) {
              if (
                targetHour < currentHour ||
                (targetHour === currentHour && targetMinute < currentMinute)
              ) {
                expected.setDate(expected.getDate() + 7);
              }
            } else if (targetDay > currentDay) {
              expected.setDate(expected.getDate() + (targetDay - currentDay));
            } else {
              expected.setDate(expected.getDate() + (7 - (currentDay - targetDay)));
            }
            weeklyScheduleCases.push({
              currentDate,
              targetDay,
              targetHour,
              targetMinute,
              expected,
            });
          }
        }
      }
    }
  }
}

const device = {
  id: deviceId,
  device_name: 'Test device',
  nickname: 'Test device',
  base_url: 'http://localhost:8000',
};

function renderComponent() {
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

  return render(EditDeviceSyncSchedule, {
    props: {
      facilityId,
      deviceId,
      goBackRoute,
    },
    routes: router,
  });
}

describe('EditDeviceSyncSchedule', () => {
  beforeEach(() => {
    jest.clearAllMocks();

    now.mockReturnValue(new Date(2026, 11, 11, 9, 0));
    NetworkLocationResource.retrieve.mockResolvedValue(device);
    TaskResource.list.mockResolvedValue([]);
    TaskResource.startTask.mockResolvedValue({});
    TaskResource.update.mockResolvedValue({});
  });

  it('disables saving until a frequency is selected', async () => {
    renderComponent();

    expect(await screen.findByText('Test device')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('does not require a day or time for an hourly schedule', async () => {
    renderComponent();

    await screen.findByText('Test device');
    await selectKSelectOption('Frequency', 'Every hour');

    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled();
    expect(screen.queryByText('Day')).not.toBeInTheDocument();
    expect(screen.queryByText('Time')).not.toBeInTheDocument();
  });

  it('requires a day and time for a weekly schedule', async () => {
    renderComponent();

    await screen.findByText('Test device');
    await selectKSelectOption('Frequency', 'Every week');

    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();

    await selectKSelectOption('Day', 'Saturday');

    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();

    await selectKSelectOption('Time', '10:00 AM');

    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled();
  });

  it('creates a schedule with the selected frequency and device', async () => {
    renderComponent();

    await screen.findByText('Test device');
    await selectKSelectOption('Frequency', 'Every hour');

    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));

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

    await screen.findByText('Test device');
    await selectKSelectOption('Frequency', 'Every hour');

    await fireEvent.click(
      screen.getByRole('checkbox', {
        name: 'If scheduled sync fails, keep trying',
      }),
    );

    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));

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

  it.each(weeklyScheduleCases)(
    'schedules the next weekly sync for the selected weekday and time',
    async ({ currentDate, targetDay, targetHour, targetMinute, expected }) => {
      now.mockReturnValue(currentDate);
      renderComponent();

      await screen.findByText('Test device');
      await selectKSelectOption('Frequency', 'Every week');
      await selectKSelectOption('Day', dayNames[days.indexOf(targetDay)]);
      await selectKSelectOption(
        'Time',
        timeLabels[targetHour][targetMinute / 30],
      );
      await fireEvent.click(screen.getByRole('button', { name: 'Save' }));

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
