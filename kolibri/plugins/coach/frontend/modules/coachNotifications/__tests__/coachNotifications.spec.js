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

  it('ignores stale poll results that resolve after switching to another class', async () => {
    const store = makeStore();

    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-A');

    let resolveStalePoll;
    notificationsResource.list.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          resolveStalePoll = resolve;
        }),
    );

    // Trigger poll for class A (in flight)
    jest.advanceTimersByTime(2000);

    // Switch to class B before class A's poll resolves
    notificationsResource.list.mockResolvedValueOnce({
      results: [{ id: 10, timestamp: '2024-01-01T09:00:00Z' }],
      coaches_polling: 1,
    });
    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-B');

    // Stale class A poll resolves with a newer timestamp
    resolveStalePoll({
      results: [{ id: 2, timestamp: '2024-01-01T12:00:00Z' }],
      coaches_polling: 1,
    });
    await global.flushPromises();

    expect(store.state.coachNotifications.notifications.map(n => n.id)).toEqual([10]);
  });

  it('ignores stale initial fetch results that resolve after switching to another class', async () => {
    const store = makeStore();

    let resolveStaleFetch;
    notificationsResource.list.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          resolveStaleFetch = resolve;
        }),
    );

    const fetchA = store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-A');

    notificationsResource.list.mockResolvedValueOnce({
      results: [{ id: 10, timestamp: '2024-01-01T09:00:00Z' }],
      coaches_polling: 1,
    });
    await store.dispatch('coachNotifications/fetchNotificationsForClass', 'class-B');

    resolveStaleFetch({
      results: [{ id: 2, timestamp: '2024-01-01T12:00:00Z' }],
      coaches_polling: 1,
    });
    await fetchA;

    expect(store.state.coachNotifications.notificationsClassroomId).toBe('class-B');
    expect(store.state.coachNotifications.notifications.map(n => n.id)).toEqual([10]);
  });
});
