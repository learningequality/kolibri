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

  describe('a reload requested during a disconnection', () => {
    // jsdom cannot navigate, so a window.location.reload() call surfaces as a
    // 'Not implemented: navigation' console error. Count those to assert on reloads.
    let consoleErrorSpy;
    const reloadCount = () =>
      consoleErrorSpy.mock.calls.filter(call =>
        String(call[0] && call[0].message ? call[0].message : call[0]).startsWith(
          'Not implemented: navigation',
        ),
      ).length;

    // xhr-mock tries handlers in registration order, so a single session
    // handler whose behavior is flipped mid-test stands in for the server
    // going down and coming back.
    let sessionUnreachable;

    beforeEach(() => {
      consoleErrorSpy = jest.spyOn(console, 'error').mockImplementation(() => {}); // eslint-disable-line no-console
      sessionUnreachable = false;
      mock.put('/session', (req, res) => {
        if (sessionUnreachable) {
          return Promise.reject(new Error());
        }
        return res
          .status(200)
          .body(JSON.stringify({ user_id: 'test_user_id', id: 'test_id' }))
          .header('Content-Type', 'application/json');
      });
      // Let startPolling below run its first session check.
      heartbeat._enabled = false;
    });

    afterEach(() => {
      consoleErrorSpy.mockRestore();
    });

    // Reproduces the scenario from the issue: the session endpoint fails at
    // the network level, and callers pass their rejections from other
    // requests to handleApiError in the given order.
    async function disconnectAndHandle(...reloadFlags) {
      sessionUnreachable = true;
      await heartbeat.startPolling();
      expect(get(connected)).toBe(false);
      for (const reloadFlag of reloadFlags) {
        const options = { shouldThrow: false };
        if (reloadFlag !== undefined) {
          options.reloadOnReconnect = reloadFlag;
        }
        await client({ url: '/api/thing' }).catch(err =>
          handleApiError({ ...options, error: err }),
        );
      }
    }

    it('stays pending when a later handleApiError call passes no reloadOnReconnect', async () => {
      await disconnectAndHandle(true, undefined);
      expect(get(reloadOnReconnect)).toBe(true);
      sessionUnreachable = false;
      await heartbeat.pollSessionEndPoint();
      expect(get(connected)).toBe(true);
      expect(reloadCount()).toBe(1);
    });

    it('is set when a later handleApiError call passes reloadOnReconnect true', async () => {
      await disconnectAndHandle(undefined, true);
      expect(get(reloadOnReconnect)).toBe(true);
      sessionUnreachable = false;
      await heartbeat.pollSessionEndPoint();
      expect(get(connected)).toBe(true);
      expect(reloadCount()).toBe(1);
    });
  });
});
