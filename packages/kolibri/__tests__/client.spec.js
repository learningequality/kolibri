import mock from 'xhr-mock';
import { get, set } from '@vueuse/core';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import { error, handleApiError, clearError } from 'kolibri/utils/appError';
import heartbeat from '../heartbeat';
import client from '../client';
import useConnection from '../internal/useConnection';

jest.mock('kolibri/urls');
jest.mock('kolibri/composables/useSnackbar');
jest.mock('kolibri/composables/useUser');

describe('client', () => {
  const { connected, reloadOnReconnect } = useConnection();

  beforeEach(() => {
    mock.setup();
    useUser.mockImplementation(() =>
      useUserMock({ sessionId: 'test_id', currentUserId: 'test_user_id' }),
    );
    jest.spyOn(heartbeat, '_sessionUrl').mockReturnValue('/session');
    jest.spyOn(heartbeat, '_wait').mockImplementation(() => {});
    heartbeat._enabled = true;
    set(connected, true);
    set(reloadOnReconnect, false);
    clearError();
  });

  afterEach(() => {
    heartbeat._enabled = false;
    set(connected, true);
    set(reloadOnReconnect, false);
    mock.teardown();
  });

  function requestAndHandle() {
    return client({ url: '/api/thing' }).catch(err =>
      handleApiError({ error: err, reloadOnReconnect: true, shouldThrow: false }),
    );
  }

  describe('a disconnection-coded failure', () => {
    beforeEach(() => {
      mock.get('/api/thing', { status: 502 });
    });

    it('is reported when the session endpoint still answers', async () => {
      mock.put('/session', {
        status: 200,
        body: JSON.stringify({ user_id: 'test_user_id', id: 'test_id' }),
        headers: { 'Content-Type': 'application/json' },
      });
      await requestAndHandle();
      expect(error.value).not.toBeNull();
      expect(get(connected)).toBe(true);
      expect(get(reloadOnReconnect)).toBe(false);
    });

    it('is left to the reconnection overlay when the session endpoint fails too', async () => {
      mock.put('/session', { status: 502 });
      await requestAndHandle();
      expect(error.value).toBeNull();
      expect(get(connected)).toBe(false);
      expect(get(reloadOnReconnect)).toBe(true);
    });
  });
});
