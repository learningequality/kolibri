import { nextTick, reactive, ref } from 'vue';
import useNotificationRefresh from '../useNotificationRefresh';

// makeStore builds a Vuex-shaped object. Pass `notifications: reactive([])`
// and mutate it to simulate notifications arriving after setup.
function makeStore({
  timestamp = 0,
  notifications = [],
  notificationsClassroomId = 'class-1',
} = {}) {
  const storeGetters = reactive({
    'coachNotifications/maxNotificationTimestamp': timestamp,
  });
  const storeState = reactive({
    coachNotifications: {
      notifications,
      notificationsClassroomId,
    },
  });
  return { getters: storeGetters, state: storeState };
}

describe('useNotificationRefresh', () => {
  it('does not fire during setup, treating pre-existing notifications as the baseline', async () => {
    const store = makeStore({
      timestamp: '2024-01-01T09:00:00Z',
      notifications: [
        { id: 1, course_session_id: 'session-123', timestamp: '2024-01-01T09:00:00Z' },
      ],
    });
    const callback = jest.fn();

    useNotificationRefresh(store, n => n.course_session_id === 'session-123', callback);
    await nextTick();

    expect(callback).not.toHaveBeenCalled();
  });

  it('fires when a new notification satisfies the predicate', async () => {
    const notifications = reactive([]);
    const store = makeStore({ notifications });
    const callback = jest.fn();

    useNotificationRefresh(store, n => n.course_session_id === 'session-123', callback);

    notifications.push({
      id: 1,
      course_session_id: 'session-123',
      timestamp: '2024-01-01T10:00:00Z',
    });
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T10:00:00Z';

    await nextTick();
    expect(callback).toHaveBeenCalledTimes(1);
  });

  it('ignores new notifications that do not satisfy the predicate', async () => {
    const notifications = reactive([]);
    const store = makeStore({ notifications });
    const callback = jest.fn();

    useNotificationRefresh(store, n => n.course_session_id === 'session-123', callback);

    notifications.push(
      { id: 1, course_session_id: 'other-session', timestamp: '2024-01-01T10:00:00Z' },
      { id: 2, course_session_id: null, timestamp: '2024-01-01T10:01:00Z' },
    );
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T10:01:00Z';

    await nextTick();
    expect(callback).not.toHaveBeenCalled();
  });

  it('fires once when several matching notifications arrive in one batch', async () => {
    const notifications = reactive([]);
    const store = makeStore({ notifications });
    const callback = jest.fn();

    useNotificationRefresh(store, n => n.course_session_id === 'session-123', callback);

    notifications.push(
      { id: 1, course_session_id: 'session-123', timestamp: '2024-01-01T10:00:00Z' },
      { id: 2, course_session_id: 'session-123', timestamp: '2024-01-01T10:01:00Z' },
    );
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T10:01:00Z';

    await nextTick();
    expect(callback).toHaveBeenCalledTimes(1);
  });

  it('advances the baseline even when no notification matched', async () => {
    const notifications = reactive([]);
    const store = makeStore({ notifications });
    const callback = jest.fn();
    const sessionId = ref('session-123');

    useNotificationRefresh(store, n => n.course_session_id === sessionId.value, callback);

    notifications.push({
      id: 1,
      course_session_id: 'other-session',
      timestamp: '2024-01-01T10:00:00Z',
    });
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T10:00:00Z';
    await nextTick();
    expect(callback).not.toHaveBeenCalled();

    // Switching to other-session later should not re-trigger on the old notification
    sessionId.value = 'other-session';
    notifications.push({
      id: 2,
      course_session_id: 'unrelated',
      timestamp: '2024-01-01T10:01:00Z',
    });
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T10:01:00Z';
    await nextTick();
    expect(callback).not.toHaveBeenCalled();
  });

  it('resets the baseline without refetching when notificationsClassroomId changes', async () => {
    const notifications = reactive([]);
    const store = makeStore({
      notifications,
      notificationsClassroomId: 'class-1',
      timestamp: '2024-01-01T09:00:00Z',
    });
    const callback = jest.fn();

    useNotificationRefresh(store, n => Boolean(n.course_session_id), callback);

    // Simulate switching to class-2 with a newer notification already in its list
    notifications.splice(0, notifications.length, {
      id: 10,
      classroom_id: 'class-2',
      course_session_id: 'session-2',
      timestamp: '2024-01-01T11:00:00Z',
    });
    store.state.coachNotifications.notificationsClassroomId = 'class-2';
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T11:00:00Z';
    await nextTick();
    expect(callback).not.toHaveBeenCalled();

    // A subsequent new notification in class-2 should trigger refetch
    notifications.unshift({
      id: 11,
      classroom_id: 'class-2',
      course_session_id: 'session-2',
      timestamp: '2024-01-01T11:05:00Z',
    });
    store.getters['coachNotifications/maxNotificationTimestamp'] = '2024-01-01T11:05:00Z';
    await nextTick();
    expect(callback).toHaveBeenCalledTimes(1);
  });
});
