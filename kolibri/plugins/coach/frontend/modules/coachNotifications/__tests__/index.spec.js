import notificationsResource from '../../../apiResources/notifications';
import coachNotifications from '../index';

jest.mock('../../../apiResources/notifications', () => ({
  __esModule: true,
  default: {
    list: jest.fn(),
  },
}));

jest.mock('kolibri/utils/appError', () => ({
  clearError: jest.fn(),
}));

describe('coachNotifications module', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('SET_NOTIFICATIONS records notificationsClassroomId when given an object payload', () => {
    const state = {
      currentClassroomId: null,
      notificationsClassroomId: null,
      notifications: [],
      poller: false,
    };

    coachNotifications.mutations.SET_NOTIFICATIONS(state, {
      notifications: [
        { id: 1, timestamp: '2024-01-01T09:00:00Z' },
        { id: 2, timestamp: '2024-01-01T10:00:00Z' },
      ],
      classroomId: 'class-1',
    });

    expect(state.notificationsClassroomId).toBe('class-1');
    expect(state.notifications.map(n => n.id)).toEqual([2, 1]);
  });

  it('fetchNotificationsForClass always updates currentClassroomId and starts only one poller', async () => {
    const state = {
      currentClassroomId: 'class-1',
      notificationsClassroomId: 'class-1',
      notifications: [],
      poller: false,
    };
    const commit = jest.fn((mutation, payload) => {
      coachNotifications.mutations[mutation](state, payload);
    });
    const dispatch = jest.fn((action, payload) => {
      if (action === 'startingPolling') {
        coachNotifications.actions.startingPolling(
          { state, commit, dispatch, getters: {} },
          payload,
        );
      }
    });

    notificationsResource.list.mockResolvedValue({
      results: [{ id: 1, timestamp: '2024-01-01T10:00:00Z' }],
      coaches_polling: 1,
    });

    await coachNotifications.actions.fetchNotificationsForClass(
      { state, commit, dispatch },
      'class-2',
    );

    expect(state.currentClassroomId).toBe('class-2');
    expect(state.notificationsClassroomId).toBe('class-2');
    expect(state.poller).toBe(true);
    expect(dispatch).toHaveBeenCalledWith('startingPolling', { coachesPolling: 1 });

    dispatch.mockClear();

    await coachNotifications.actions.fetchNotificationsForClass(
      { state, commit, dispatch },
      'class-3',
    );

    expect(state.currentClassroomId).toBe('class-3');
    expect(state.notificationsClassroomId).toBe('class-3');
    expect(dispatch).not.toHaveBeenCalledWith('startingPolling', expect.anything());
  });
});
