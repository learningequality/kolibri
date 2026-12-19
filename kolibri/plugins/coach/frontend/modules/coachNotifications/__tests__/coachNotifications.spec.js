import Vuex from 'vuex';
import { createLocalVue } from '@vue/test-utils';
import notificationsResource from '../../../apiResources/notifications';
import coachNotifications from '../index';

jest.mock('../../../apiResources/notifications', () => ({
  list: jest.fn(),
}));

const localVue = createLocalVue();
localVue.use(Vuex);

function makeStore() {
  return new Vuex.Store({
    modules: {
      coachNotifications: {
        ...coachNotifications,
        state: () => ({
          currentClassroomId: null,
          notifications: [],
          notificationsClassroomId: null,
          poller: null,
        }),
      },
      classSummary: {
        namespaced: true,
        actions: {
          updateWithNotifications: jest.fn(),
        },
      },
    },
  });
}

describe('coachNotifications store module', () => {
  beforeEach(() => {
    jest.useFakeTimers();
    notificationsResource.list.mockReset();
    notificationsResource.list.mockResolvedValue({
      results: [{ id: 1, timestamp: '2024-01-01T10:00:00Z' }],
      coaches_polling: 1,
    });
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('polls only the current class after switching from class A -> class list -> class B', async () => {
    const store = makeStore();

    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-A');
    expect(store.state.coachNotifications.currentClassroomId).toBe('class-A');
    expect(store.state.coachNotifications.notificationsClassroomId).toBe('class-A');

    // Simulate navigating to class list where stopPolling may or may not run,
    // then opening class B.
    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-B');
    expect(store.state.coachNotifications.currentClassroomId).toBe('class-B');
    expect(store.state.coachNotifications.notificationsClassroomId).toBe('class-B');

    notificationsResource.list.mockClear();
    jest.advanceTimersByTime(2000);
    await global.flushPromises();

    expect(notificationsResource.list).toHaveBeenCalledTimes(1);
    expect(notificationsResource.list).toHaveBeenCalledWith(
      expect.objectContaining({ classroom_id: 'class-B' }),
    );
  });

  it('runs only one polling chain regardless of how many classes are loaded', async () => {
    const store = makeStore();

    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-A');
    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-B');
    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-C');

    notificationsResource.list.mockClear();
    jest.advanceTimersByTime(2000);
    await global.flushPromises();

    expect(notificationsResource.list).toHaveBeenCalledTimes(1);
    expect(notificationsResource.list).toHaveBeenCalledWith(
      expect.objectContaining({ classroom_id: 'class-C' }),
    );
  });
});
