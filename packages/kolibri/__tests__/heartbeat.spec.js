import mock from 'xhr-mock';
import redirectBrowser from 'kolibri/utils/redirectBrowser';
import { get, set } from '@vueuse/core';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import useSnackbar, { useSnackbarMock } from 'kolibri/composables/useSnackbar'; // eslint-disable-line
import { ref } from 'vue';
import { DisconnectionErrorCodes } from 'kolibri/constants';
import { pageVisible } from 'kolibri/utils/browserInfo';
import { HeartBeat } from '../heartbeat.js';
import { trs } from '../internal/disconnection';
import { stubWindowLocation } from 'testUtils'; // eslint-disable-line

jest.mock('kolibri/utils/redirectBrowser');
jest.mock('kolibri/urls');
jest.mock('lockr');
jest.mock('kolibri/composables/useSnackbar');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/utils/browserInfo', () => {
  const actual = jest.requireActual('kolibri/utils/browserInfo');
  const { ref } = jest.requireActual('vue');
  return {
    ...actual,
    pageVisible: ref(true),
  };
});

let mockSetSession;

describe('HeartBeat', function () {
  stubWindowLocation(beforeAll, afterAll);
  // replace the real XHR object with the mock XHR object before each test
  beforeEach(() => {
    mock.setup();
    mockSetSession = jest.fn();
    useUser.mockImplementation(() =>
      useUserMock({
        sessionId: 'test_id',
        currentUserId: 'test_user_id',
        setSession: mockSetSession,
      }),
    );
  });

  // put the real XHR object back and clear the mocks after each test
  afterEach(() => mock.teardown());

  describe('constructor method', function () {
    it('should set the setUserActive method to a bound method', function () {
      const test = new HeartBeat();
      expect(HeartBeat.prototype.setUserActive).not.toEqual(test.setUserActive);
    });
    it('should set the pollSessionEndPoint method to a bound method', function () {
      const test = new HeartBeat();
      expect(HeartBeat.prototype.pollSessionEndPoint).not.toEqual(test.pollSessionEndPoint);
    });
    it('should call the setUserInactive method', function () {
      const spy = jest.spyOn(HeartBeat.prototype, 'setUserInactive');
      new HeartBeat();
      expect(spy).toHaveBeenCalledTimes(1);
      spy.mockRestore();
    });
    it('should not call the startPolling method', function () {
      const spy = jest.spyOn(HeartBeat.prototype, 'startPolling');
      new HeartBeat();
      expect(spy).not.toHaveBeenCalled();
      spy.mockRestore();
    });
  });
  describe('startPolling method', function () {
    let heartBeat;
    let pollSessionEndPointStub;
    beforeEach(function () {
      heartBeat = new HeartBeat();
      pollSessionEndPointStub = jest
        .spyOn(heartBeat, 'pollSessionEndPoint')
        .mockReturnValue(Promise.resolve());
    });
    it('should call pollSessionEndPoint if not currently enabled', function () {
      heartBeat._enabled = false;
      heartBeat.startPolling();
      expect(pollSessionEndPointStub).toHaveBeenCalledTimes(1);
    });
    it('should not call pollSessionEndPoint if currently enabled', function () {
      heartBeat._enabled = true;
      heartBeat.startPolling();
      expect(pollSessionEndPointStub).toHaveBeenCalledTimes(0);
    });
    it('should return _activePromise if currently defined and _enabled true', function () {
      heartBeat._enabled = true;
      heartBeat._activePromise = 'test';
      expect(heartBeat.startPolling()).toEqual('test');
    });
    it('should return a Promise if _activePromise is not defined and _enabled is true', function () {
      heartBeat._enabled = true;
      delete heartBeat._activePromise;
      expect(heartBeat.startPolling()).toBeInstanceOf(Promise);
    });
  });
  describe('pollSessionEndPoint method', function () {
    let heartBeat;
    let _checkSessionStub;
    beforeEach(function () {
      heartBeat = new HeartBeat();
      heartBeat.active = false;
      heartBeat._enabled = true;
      _checkSessionStub = jest.spyOn(heartBeat, '_checkSession').mockReturnValue(Promise.resolve());
    });
    it('should call setUserInactive', function () {
      const spy = jest.spyOn(heartBeat, 'setUserInactive');
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(spy).toHaveBeenCalledTimes(1);
      });
    });
    it('should call _wait', function () {
      const spy = jest.spyOn(heartBeat, '_wait');
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(spy).toHaveBeenCalledTimes(1);
      });
    });
    it('should set _timerId to a setTimeout identifier', function () {
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(typeof heartBeat._timerId).toEqual('number');
      });
    });
    it('should call _checkSession if no _activePromise property', function () {
      heartBeat.pollSessionEndPoint();
      expect(_checkSessionStub).toHaveBeenCalledTimes(1);
    });
    it('should call remove _activePromise property once the session check is complete', function () {
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(heartBeat._activePromise).toBeUndefined();
      });
    });
    it('should call setUserInactive once the session check is complete if enabled', function () {
      const setUserInactiveStub = jest.spyOn(heartBeat, 'setUserInactive');
      heartBeat._enabled = true;
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(setUserInactiveStub).toHaveBeenCalledTimes(1);
      });
    });
    it('should not call setUserInactive once the session check is complete if not enabled', function () {
      const setUserInactiveStub = jest.spyOn(heartBeat, 'setUserInactive');
      heartBeat._enabled = false;
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(setUserInactiveStub).toHaveBeenCalledTimes(0);
      });
    });
    it('should call _wait once the session check is complete if enabled', function () {
      const _waitStub = jest.spyOn(heartBeat, '_wait');
      heartBeat._enabled = true;
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(_waitStub).toHaveBeenCalledTimes(1);
      });
    });
    it('should not call _wait once the session check is complete if not enabled', function () {
      const _waitStub = jest.spyOn(heartBeat, '_wait');
      heartBeat._enabled = false;
      return heartBeat.pollSessionEndPoint().then(() => {
        expect(_waitStub).toHaveBeenCalledTimes(0);
      });
    });
    it('should not call _checkSession if there is an _activePromise property', function () {
      heartBeat._activePromise = Promise.resolve();
      heartBeat.pollSessionEndPoint();
      expect(_checkSessionStub).toHaveBeenCalledTimes(0);
    });
    it('should not call _checkSession if it is not enabled', function () {
      heartBeat._enabled = false;
      heartBeat.pollSessionEndPoint();
      expect(_checkSessionStub).toHaveBeenCalledTimes(0);
    });
    describe('and activity is detected', function () {
      beforeEach(function () {
        heartBeat._active = true;
      });
      it('should call _setActivityListeners', function () {
        const spy = jest.spyOn(heartBeat, '_setActivityListeners');
        heartBeat.pollSessionEndPoint();
        expect(spy).toHaveBeenCalledTimes(1);
      });
    });
  });
  describe('monitorDisconnect method', function () {
    let heartBeat, snackbar;
    beforeAll(function () {
      snackbar = {
        snackbarIsVisible: ref(false),
        snackbarOptions: ref({
          text: '',
          autoDismiss: true,
        }),
      };
      useSnackbar.mockImplementation(() => useSnackbarMock(snackbar));
    });
    beforeEach(function () {
      heartBeat = new HeartBeat();
      jest.spyOn(heartBeat, '_wait').mockImplementation(() => {});
      heartBeat.monitorDisconnect();
    });
    it('should set connected to false', function () {
      expect(get(heartBeat._connection.connected)).toEqual(false);
    });
    it('should set reconnectTime to not null', function () {
      expect(get(heartBeat._connection.reconnectTime)).not.toEqual(null);
    });
    it('should set current snackbar to disconnected', function () {
      expect(get(snackbar.snackbarIsVisible)).toEqual(true);
      expect(
        get(snackbar.snackbarOptions).text.startsWith(
          'Disconnected from server. Will try to reconnect in',
        ),
      ).toEqual(true);
    });
    it('should not do anything if it already knows it is disconnected', function () {
      set(heartBeat._connection.reconnectTime, 'fork');
      heartBeat.monitorDisconnect();
      expect(get(heartBeat._connection.reconnectTime)).toEqual('fork');
    });
    describe('reconnect backoff', function () {
      beforeEach(function () {
        // Re-arm after the outer beforeEach's monitorDisconnect()
        set(heartBeat._connection.connected, true);
      });
      afterEach(function () {
        set(pageVisible, true);
      });
      it('should retry soon when a page the user is looking at loses the server', function () {
        set(pageVisible, true);
        heartBeat.monitorDisconnect();
        expect(get(heartBeat._connection.reconnectTime)).toEqual(5);
      });
      it('should back off completely when the page is not visible', function () {
        set(pageVisible, false);
        heartBeat.monitorDisconnect();
        expect(get(heartBeat._connection.reconnectTime)).toEqual(600);
      });
      it('should back off for a server overload rather than an unreachable server', function () {
        set(pageVisible, true);
        heartBeat.monitorDisconnect(502);
        expect(get(heartBeat._connection.reconnectTime)).toEqual(60);
      });
    });
  });
  describe('confirmDisconnect method', function () {
    let heartBeat, snackbar;
    beforeEach(function () {
      // xhr-mock logs console.error when a handler rejects.
      jest.spyOn(console, 'error').mockImplementation(() => {}); // eslint-disable-line no-console
      snackbar = {
        snackbarIsVisible: ref(false),
        snackbarOptions: ref({
          text: '',
          autoDismiss: true,
        }),
      };
      useSnackbar.mockImplementation(() => useSnackbarMock(snackbar));
      heartBeat = new HeartBeat();
      heartBeat._enabled = true;
      // useConnection is shared, so an earlier disconnection test leaves it disconnected.
      set(heartBeat._connection.connected, true);
      jest.spyOn(heartBeat, '_sessionUrl').mockReturnValue('url');
      jest.spyOn(heartBeat, '_wait').mockImplementation(() => {});
    });
    afterEach(function () {
      console.error.mockRestore(); // eslint-disable-line no-console
    });
    it('should leave the page connected when the session endpoint still answers', function () {
      mock.put(/.*/, {
        status: 200,
        body: JSON.stringify({ user_id: 'test_user_id', id: 'test_id' }),
        headers: { 'Content-Type': 'application/json' },
      });
      return heartBeat.confirmDisconnect().then(() => {
        expect(get(heartBeat._connection.connected)).toEqual(true);
        expect(get(snackbar.snackbarIsVisible)).toEqual(false);
      });
    });
    it('should declare the disconnection when the session endpoint is unreachable too', function () {
      mock.put(/.*/, () => Promise.reject(new Error()));
      return heartBeat.confirmDisconnect().then(() => {
        expect(get(heartBeat._connection.connected)).toEqual(false);
        expect(get(snackbar.snackbarIsVisible)).toEqual(true);
      });
    });
    it('should leave a disconnection it has already declared to the reconnect backoff', function () {
      let polls = 0;
      mock.put(/.*/, () => {
        polls += 1;
        return Promise.reject(new Error());
      });
      return heartBeat
        .confirmDisconnect()
        .then(() => heartBeat.confirmDisconnect())
        .then(() => {
          expect(polls).toEqual(1);
        });
    });
    it('should declare the disconnection unconfirmed when nothing is polling the session', function () {
      heartBeat._enabled = false;
      return heartBeat.confirmDisconnect().then(() => {
        expect(get(heartBeat._connection.connected)).toEqual(false);
      });
    });
  });
  describe('_checkSession method', function () {
    let heartBeat;
    beforeEach(function () {
      heartBeat = new HeartBeat();
      jest.spyOn(heartBeat, '_sessionUrl').mockReturnValue('url');
    });
    it('should sign out if an auto logout is detected', function () {
      useUser.mockImplementation(() =>
        useUserMock({
          sessionId: 'test',
          currentUserId: 'current',
          setSession: mockSetSession,
        }),
      );
      mock.put(/.*/, {
        status: 200,
        body: JSON.stringify({ user_id: null, id: 'current' }),
        headers: { 'Content-Type': 'application/json' },
      });
      const stub = jest.spyOn(heartBeat, 'signOutDueToInactivity');
      return heartBeat._checkSession().finally(() => {
        expect(stub).toHaveBeenCalledTimes(1);
      });
    });
    it('should redirect if a change in user is detected', function () {
      useUser.mockImplementation(() =>
        useUserMock({
          sessionId: 'test',
          currentUserId: 'current',
          setSession: mockSetSession,
        }),
      );
      redirectBrowser.mockReset();
      mock.put(/.*/, {
        status: 200,
        body: JSON.stringify({ user_id: 'nottest', id: 'current' }),
        headers: { 'Content-Type': 'application/json' },
      });
      return heartBeat._checkSession().finally(() => {
        expect(redirectBrowser).toHaveBeenCalledTimes(1);
      });
    });
    it('should not sign out if user_id changes but session is being set for first time', function () {
      useUser.mockImplementation(() =>
        useUserMock({
          sessionId: undefined,
          currentUserId: undefined,
          setSession: mockSetSession,
        }),
      );
      mock.put(/.*/, {
        status: 200,
        body: JSON.stringify({ user_id: null, id: 'current' }),
        headers: { 'Content-Type': 'application/json' },
      });
      const stub = jest.spyOn(heartBeat, 'signOutDueToInactivity');
      return heartBeat._checkSession().finally(() => {
        expect(stub).toHaveBeenCalledTimes(0);
      });
    });
    it('should call setSession with a clientNow value that is between the start and finish of the poll', function () {
      useUser.mockImplementation(() =>
        useUserMock({
          sessionId: 'test',
          currentUserId: 'current',
          setSession: mockSetSession,
        }),
      );
      jest.useFakeTimers({
        now: 1700000000000,
        doNotFake: [
          'hrtime',
          'nextTick',
          'performance',
          'queueMicrotask',
          'requestAnimationFrame',
          'cancelAnimationFrame',
          'requestIdleCallback',
          'cancelIdleCallback',
          'setImmediate',
          'clearImmediate',
          'setInterval',
          'clearInterval',
          'setTimeout',
          'clearTimeout',
          'Temporal',
          'Intl',
        ],
      });
      const serverTime = new Date().toJSON();
      mock.put(/.*/, {
        status: 200,
        body: JSON.stringify({ user_id: 'test', id: 'current', server_time: serverTime }),
        headers: { 'Content-Type': 'application/json' },
      });
      const start = new Date();
      return heartBeat._checkSession().finally(() => {
        const end = new Date();
        jest.useRealTimers();
        expect(mockSetSession).toHaveBeenCalledTimes(1);
        expect(mockSetSession.mock.calls[0][0]['session']['server_time']).toEqual(serverTime);
        expect(mockSetSession.mock.calls[0][0]['clientNow'].getTime()).toBeGreaterThanOrEqual(
          start.getTime(),
        );
        expect(mockSetSession.mock.calls[0][0]['clientNow'].getTime()).toBeLessThanOrEqual(
          end.getTime(),
        );
      });
    });
    describe('when is connected', function () {
      // Don't test for 0, as it is not a real error code.
      // Rather it is the status code that our request client library returns
      // when the connection is refused by the host, or is otherwise unable to connect.
      // What happens for a zero code is tested later in this file.
      DisconnectionErrorCodes.filter(code => code !== 0).forEach(errorCode => {
        it('should call monitorDisconnect if it receives error code ' + errorCode, function () {
          const monitorStub = jest.spyOn(heartBeat, 'monitorDisconnect');
          mock.put(/.*/, {
            status: errorCode,
            headers: { 'Content-Type': 'application/json' },
          });
          return heartBeat._checkSession().finally(() => {
            expect(monitorStub).toHaveBeenCalledTimes(1);
          });
        });
      });
    });
    describe('when not connected', function () {
      let snackbar;
      beforeEach(function () {
        // xhr-mock logs console.error when no handler matches or a handler
        // rejects; suppress it for all disconnection tests.
        jest.spyOn(console, 'error').mockImplementation(() => {}); // eslint-disable-line no-console
        snackbar = {
          snackbarIsVisible: ref(false),
          snackbarOptions: ref({
            text: '',
            autoDismiss: true,
          }),
        };
        useSnackbar.mockImplementation(() => useSnackbarMock(snackbar));
        heartBeat.monitorDisconnect();
      });
      afterEach(function () {
        console.error.mockRestore(); // eslint-disable-line no-console
      });
      it('should set snackbar to trying to reconnect', function () {
        const session = heartBeat._checkSession();
        expect(get(snackbar.snackbarIsVisible)).toEqual(true);
        expect(get(snackbar.snackbarOptions).text).toEqual(trs.$tr('tryingToReconnect'));
        return session;
      });
      DisconnectionErrorCodes.filter(code => code !== 0).forEach(errorCode => {
        it('should set snackbar to disconnected for error code ' + errorCode, function () {
          jest.spyOn(heartBeat, 'monitorDisconnect');
          mock.put(/.*/, {
            status: errorCode,
            headers: { 'Content-Type': 'application/json' },
          });
          heartBeat._wait = jest.fn();
          return heartBeat._checkSession().finally(() => {
            expect(get(snackbar.snackbarIsVisible)).toEqual(true);
            expect(
              get(snackbar.snackbarOptions).text.startsWith(
                'Disconnected from server. Will try to reconnect in',
              ),
            ).toEqual(true);
          });
        });
      });
      it('should set snackbar to disconnected for error code 0', function () {
        jest.spyOn(heartBeat, 'monitorDisconnect');
        mock.put(/.*/, () => Promise.reject(new Error()));
        return heartBeat._checkSession().finally(() => {
          expect(get(snackbar.snackbarIsVisible)).toEqual(true);
          expect(
            get(snackbar.snackbarOptions).text.startsWith(
              'Disconnected from server. Will try to reconnect in',
            ),
          ).toEqual(true);
        });
      });
      it('should increase the reconnect time when it fails to connect', function () {
        mock.put(/.*/, () => Promise.reject(new Error()));
        set(heartBeat._connection.reconnectTime, 5);
        return heartBeat._checkSession().finally(() => {
          const oldReconnectTime = get(heartBeat._connection.reconnectTime);
          return heartBeat._checkSession().finally(() => {
            expect(get(heartBeat._connection.reconnectTime)).toBeGreaterThan(oldReconnectTime);
          });
        });
      });
      describe('and then gets reconnected', function () {
        beforeEach(function () {
          mock.put(/.*/, {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        });
        it('should set snackbar to reconnected', function () {
          return heartBeat._checkSession().finally(() => {
            expect(get(snackbar.snackbarIsVisible)).toEqual(true);
            expect(get(snackbar.snackbarOptions).text).toEqual(trs.$tr('successfullyReconnected'));
          });
        });
        it('should set connected to true', function () {
          return heartBeat._checkSession().finally(() => {
            expect(get(heartBeat._connection.connected)).toEqual(true);
          });
        });
        it('should set reconnect time to null', function () {
          return heartBeat._checkSession().finally(() => {
            expect(get(heartBeat._connection.reconnectTime)).toEqual(null);
          });
        });
      });
    });
  });
});
