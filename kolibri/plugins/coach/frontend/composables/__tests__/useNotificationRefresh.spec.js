import { nextTick, reactive, ref } from 'vue';
import useNotificationRefresh from '../useNotificationRefresh';

function makeStore(initialNotifications = [], classroomId = 'class-1') {
  const state = reactive({
    coachNotifications: {
      notifications: initialNotifications,
      notificationsClassroomId: classroomId,
    },
  });
  return {
    state,
    getters: {
      get 'coachNotifications/maxNotificationTimestamp'() {
        const list = state.coachNotifications.notifications;
        return list.length > 0 ? list[0].timestamp : 0;
      },
    },
  };
}

describe('useNotificationRefresh', () => {
  it('calls refetch when a newer notification matches isRelevant', async () => {
    const store = makeStore([
      { id: 1, course_session_id: 'session-1', timestamp: '2024-01-01T10:00:00Z' },
    ]);
    const refetch = jest.fn();
    useNotificationRefresh(store, n => n.course_session_id === 'session-1', refetch);

    store.state.coachNotifications.notifications = [
      { id: 2, course_session_id: 'session-1', timestamp: '2024-01-01T10:01:00Z' },
      ...store.state.coachNotifications.notifications,
    ];
    await nextTick();

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('fires once when several matching notifications arrive in one batch', async () => {
    const store = makeStore([
      { id: 1, course_session_id: 'session-1', timestamp: '2024-01-01T10:00:00Z' },
    ]);
    const refetch = jest.fn();
    useNotificationRefresh(store, n => n.course_session_id === 'session-1', refetch);

    store.state.coachNotifications.notifications = [
      { id: 3, course_session_id: 'session-1', timestamp: '2024-01-01T10:02:00Z' },
      { id: 2, course_session_id: 'session-1', timestamp: '2024-01-01T10:01:00Z' },
      ...store.state.coachNotifications.notifications,
    ];
    await nextTick();

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('does not call refetch when no newer notification matches isRelevant, and advances baseline', async () => {
    const store = makeStore([
      { id: 1, course_session_id: 'session-1', timestamp: '2024-01-01T10:00:00Z' },
    ]);
    const sessionId = ref('session-1');
    const refetch = jest.fn();
    useNotificationRefresh(store, n => n.course_session_id === sessionId.value, refetch);

    store.state.coachNotifications.notifications = [
      { id: 2, course_session_id: 'other-session', timestamp: '2024-01-01T10:01:00Z' },
      ...store.state.coachNotifications.notifications,
    ];
    await nextTick();

    expect(refetch).not.toHaveBeenCalled();

    // Even if the predicate now matches id 2, the baseline has already moved past
    // 10:01, so a newer non-matching notification does not trigger a refetch.
    sessionId.value = 'other-session';
    store.state.coachNotifications.notifications = [
      { id: 3, course_session_id: 'session-1', timestamp: '2024-01-01T10:02:00Z' },
      ...store.state.coachNotifications.notifications,
    ];
    await nextTick();

    expect(refetch).not.toHaveBeenCalled();
  });

  it('does not call refetch for notifications at or older than the baseline', async () => {
    const store = makeStore([
      { id: 2, course_session_id: 'session-1', timestamp: '2024-01-01T10:05:00Z' },
    ]);
    const refetch = jest.fn();
    useNotificationRefresh(store, n => n.course_session_id === 'session-1', refetch);

    store.state.coachNotifications.notifications = [
      { id: 2, course_session_id: 'session-1', timestamp: '2024-01-01T10:05:00Z' },
      { id: 1, course_session_id: 'session-1', timestamp: '2024-01-01T10:00:00Z' },
    ];
    await nextTick();

    expect(refetch).not.toHaveBeenCalled();
  });

  it('resets baseline on class switch without refetching, even when class A was newer than class B', async () => {
    const store = makeStore(
      [{ id: 1, course_session_id: 'session-a', timestamp: '2024-01-01T12:00:00Z' }],
      'class-A',
    );
    const refetch = jest.fn();
    useNotificationRefresh(store, n => Boolean(n.course_session_id), refetch);

    // Switch to class B whose newest notification is older than class A's
    store.state.coachNotifications.notificationsClassroomId = 'class-B';
    store.state.coachNotifications.notifications = [
      { id: 2, course_session_id: 'session-b', timestamp: '2024-01-01T10:00:00Z' },
    ];
    await nextTick();

    expect(refetch).not.toHaveBeenCalled();

    // A new notification in class B (11:00) is newer than B's baseline (10:00),
    // even though it is still older than class A's newest (12:00).
    store.state.coachNotifications.notifications = [
      { id: 3, course_session_id: 'session-b', timestamp: '2024-01-01T11:00:00Z' },
      ...store.state.coachNotifications.notifications,
    ];
    await nextTick();

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('resets baseline to 0 when switching to a class with no notifications', async () => {
    const store = makeStore(
      [{ id: 1, course_session_id: 'session-a', timestamp: '2024-01-01T12:00:00Z' }],
      'class-A',
    );
    const refetch = jest.fn();
    useNotificationRefresh(store, n => Boolean(n.course_session_id), refetch);

    store.state.coachNotifications.notificationsClassroomId = 'class-B';
    store.state.coachNotifications.notifications = [];
    await nextTick();

    expect(refetch).not.toHaveBeenCalled();

    store.state.coachNotifications.notifications = [
      { id: 2, course_session_id: 'session-b', timestamp: '2024-01-01T09:00:00Z' },
    ];
    await nextTick();

    expect(refetch).toHaveBeenCalledTimes(1);
  });
});
