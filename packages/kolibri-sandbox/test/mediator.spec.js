import Mediator from '../src/mediator';

describe('Mediator', () => {
  let mediator;
  beforeEach(() => {
    mediator = new Mediator(window);
  });
  afterEach(() => {
    mediator.destroy();
  });
  describe('handleMessage method', () => {
    it('should return undefined when an event not matching the data schema is received', () => {
      expect(mediator.handleMessage({ data: {} })).toBeUndefined();
    });
    it('should call a registered callback that matches the specified namespace and event', () => {
      const callback = jest.fn();
      const data = 'testData';
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      mediator.__messageHandlers[nameSpace] = {
        [event]: [callback],
      };
      mediator.handleMessage({ data: { event, nameSpace, data } });
      expect(callback).toHaveBeenCalledWith(data);
    });
    it('should call a registered callback even if another callback registered for the same event errors', () => {
      jest.spyOn(console, 'debug').mockImplementation(() => {}); // eslint-disable-line no-console
      const callback = jest.fn();
      const callbackError = jest.fn(() => {
        throw new Error();
      });
      const data = 'testData';
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      mediator.__messageHandlers[nameSpace] = {
        [event]: [callbackError, callback],
      };
      mediator.handleMessage({ data: { event, nameSpace, data } });
      expect(callback).toHaveBeenCalledWith(data);
    });
    it('should debug log if a callback registered for the same event errors', () => {
      jest.spyOn(console, 'debug').mockImplementation(() => {}); // eslint-disable-line no-console
      const callbackError = jest.fn(() => {
        throw new Error();
      });
      const data = 'testData';
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      mediator.__messageHandlers[nameSpace] = {
        [event]: [callbackError],
      };
      mediator.handleMessage({ data: { event, nameSpace, data } });
      expect(console.debug).toHaveBeenCalledTimes(2); // eslint-disable-line no-console
    });
    describe('when restricted to a source window', () => {
      // Two main-side clients can share a window - a custom channel and the content
      // overlay opened from it - and each must only hear its own iframe.
      const message = source => ({ source, data: { event: 'e', nameSpace: 'n', data: 1 } });
      let current;
      let restricted;
      let callback;
      beforeEach(() => {
        current = {};
        restricted = new Mediator({}, { source: current });
        callback = jest.fn();
        restricted.registerMessageHandler({ event: 'e', nameSpace: 'n', callback });
      });
      afterEach(() => {
        restricted.destroy();
      });

      it('should handle a message from its source', () => {
        restricted.handleMessage(message(current));
        expect(callback).toHaveBeenCalledWith(1);
      });
      it('should ignore a message from any other window', () => {
        restricted.handleMessage(message(window));
        expect(callback).not.toHaveBeenCalled();
      });
    });
    describe('when restricted to allowed origins', () => {
      const message = origin => ({ origin, data: { event: 'e', nameSpace: 'n', data: 1 } });
      let restricted;
      let callback;
      beforeEach(() => {
        restricted = new Mediator(
          {},
          {
            targetOrigin: 'http://sandbox.test',
            allowedOrigins: ['http://sandbox.test', 'http://kolibri.test'],
          },
        );
        callback = jest.fn();
        restricted.registerMessageHandler({ event: 'e', nameSpace: 'n', callback });
      });
      afterEach(() => {
        restricted.destroy();
      });

      it('should handle a message from an allowed origin', () => {
        restricted.handleMessage(message('http://sandbox.test'));
        restricted.handleMessage(message('http://kolibri.test'));
        expect(callback).toHaveBeenCalledTimes(2);
        expect(callback).toHaveBeenCalledWith(1);
      });
      it('should ignore a message from any other origin', () => {
        restricted.handleMessage(message('http://evil.test'));
        expect(callback).not.toHaveBeenCalled();
      });
      it('should ignore a message with an empty or missing origin', () => {
        restricted.handleMessage(message(''));
        restricted.handleMessage(message(undefined));
        expect(callback).not.toHaveBeenCalled();
      });
    });
  });
  describe('dispatch method', () => {
    it('should run the matching callbacks without posting to any window', () => {
      const posted = jest.spyOn(window, 'postMessage');
      const callback = jest.fn();
      mediator.registerMessageHandler({ event: 'e', nameSpace: 'n', callback });

      mediator.dispatch({ event: 'e', nameSpace: 'n', data: 1 });

      expect(callback).toHaveBeenCalledWith(1);
      expect(posted).not.toHaveBeenCalled();
      posted.mockRestore();
    });
  });
  describe('sending to a distinct remote', () => {
    const message = { data: 'testData', event: 'testEvent', nameSpace: 'testNameSpace' };
    let remote;
    let withRemote;
    let posted;
    beforeEach(() => {
      remote = { postMessage: jest.fn() };
      withRemote = new Mediator(remote);
      posted = jest.spyOn(window, 'postMessage');
    });
    afterEach(() => {
      posted.mockRestore();
      withRemote.destroy();
    });

    it('sendLocalMessage should post the message to the local window only', () => {
      withRemote.sendLocalMessage(message);
      expect(posted).toHaveBeenCalledWith(message, window.location.origin);
      expect(remote.postMessage).not.toHaveBeenCalled();
    });
    it('sendMessage should post the message to the remote only', () => {
      withRemote.sendMessage(message);
      expect(remote.postMessage).toHaveBeenCalledWith(message, window.location.origin);
      expect(posted).not.toHaveBeenCalled();
    });
    it('should post to the configured targetOrigin instead of wildcard', () => {
      const targeted = new Mediator(remote, { targetOrigin: 'http://sandbox.test' });
      targeted.sendMessage(message);
      expect(remote.postMessage).toHaveBeenCalledWith(message, 'http://sandbox.test');
      targeted.sendLocalMessage(message);
      expect(posted).toHaveBeenCalledWith(message, window.location.origin);
      targeted.request(message);
      expect(remote.postMessage).toHaveBeenLastCalledWith(message, 'http://sandbox.test', [
        expect.any(MessagePort),
      ]);
      remote.postMessage.mock.calls[1][2][0].close();
      targeted.destroy();
    });
    describe('request method', () => {
      const replyPort = () => remote.postMessage.mock.calls[0][2][0];

      it('should post the request to the remote with a port to answer on', () => {
        withRemote.request(message);
        expect(remote.postMessage).toHaveBeenCalledWith(message, window.location.origin, [
          expect.any(MessagePort),
        ]);
        replyPort().close();
      });
      it('should resolve with the result answered on the port', async () => {
        const reply = withRemote.request(message);
        replyPort().postMessage({ result: { found: true } });
        await expect(reply).resolves.toEqual({ found: true });
      });
      it('should reject with the error answered on the port', async () => {
        const reply = withRemote.request(message);
        replyPort().postMessage({ error: 'Not found', status: 404 });
        await expect(reply).rejects.toThrow('Not found');
        await expect(reply).rejects.toMatchObject({ status: 404 });
      });
    });
  });
  describe('handling a message that carries a port', () => {
    it('should hand the port to the callback with the data', () => {
      const callback = jest.fn();
      const { port1, port2 } = new MessageChannel();
      mediator.registerMessageHandler({ event: 'e', nameSpace: 'n', callback });

      mediator.handleMessage({ data: { event: 'e', nameSpace: 'n', data: 1 }, ports: [port2] });

      expect(callback).toHaveBeenCalledWith(1, port2);
      port1.close();
    });
    it.each(['unanswered', 'constructor'])(
      'should answer with 501 when no callback handles %s on a sourced mediator',
      event => {
        const sourced = new Mediator(window, { source: window });
        const port = { postMessage: jest.fn() };
        sourced.registerMessageHandler({ nameSpace: 'n', event: 'known', callback: jest.fn() });

        try {
          expect(() => {
            sourced.handleMessage({
              source: window,
              data: { event, nameSpace: 'n', data: 1 },
              ports: [port],
            });
          }).not.toThrow();
          expect(port.postMessage).toHaveBeenCalledWith({
            error: `No handler for n ${event}`,
            status: 501,
          });
        } finally {
          sourced.destroy();
        }
      },
    );
    it('should leave answering to another mediator when it hears every source', () => {
      const port = { postMessage: jest.fn() };

      mediator.handleMessage({
        data: { event: 'unanswered', nameSpace: 'n', data: 1 },
        ports: [port],
      });

      expect(port.postMessage).not.toHaveBeenCalled();
    });
  });
  describe('registerMessageHandler method', () => {
    it('should add a callback to the array of callbacks for that nameSpace and event', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      mediator.registerMessageHandler({ event, nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({
        [nameSpace]: {
          [event]: [callback],
        },
      });
    });
    it('should add two callbacks to the array of callbacks for that nameSpace and event when called repeatedly', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      const callback1 = jest.fn();
      mediator.registerMessageHandler({ event, nameSpace, callback });
      mediator.registerMessageHandler({ event, nameSpace, callback: callback1 });
      expect(mediator.__messageHandlers).toEqual({
        [nameSpace]: {
          [event]: [callback, callback1],
        },
      });
    });
    it('should not add a callback to the array of callbacks for that nameSpace and event if the callback is not a function', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = 'testcallback';
      mediator.registerMessageHandler({ event, nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({});
    });
    it('should not add a callback to the array of callbacks for that nameSpace if event is not defined', () => {
      const nameSpace = 'testNameSpace';
      const callback = jest.fn();
      mediator.registerMessageHandler({ nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({});
    });
    it('should not add a callback to the array of callbacks if nameSpace is not defined', () => {
      const callback = jest.fn();
      const event = 'testEvent';
      mediator.registerMessageHandler({ event, callback });
      expect(mediator.__messageHandlers).toEqual({});
    });
  });
  describe('removeMessageHandler method', () => {
    it('should do nothing if there are no registered handlers', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      mediator.removeMessageHandler({ event, nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({});
    });
    it('should do nothing if there are no registered handlers for that event', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      const testData = {
        otherEvent: [callback],
      };
      mediator.__messageHandlers[nameSpace] = testData;
      mediator.removeMessageHandler({ event, nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({
        [nameSpace]: testData,
      });
    });
    it('should do nothing if the passed in callback does not match registered handlers for that event', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      const otherCallback = jest.fn();
      const testData = {
        [event]: [otherCallback],
      };
      mediator.__messageHandlers[nameSpace] = testData;
      mediator.removeMessageHandler({ event, nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({
        [nameSpace]: testData,
      });
    });
    it('should remove the passed in callback if it matches a registered handler for that event', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      const otherCallback = jest.fn();
      const testData = {
        [event]: [callback, otherCallback],
      };
      mediator.__messageHandlers[nameSpace] = testData;
      mediator.removeMessageHandler({ event, nameSpace, callback });
      expect(mediator.__messageHandlers).toEqual({
        [nameSpace]: {
          [event]: [otherCallback],
        },
      });
    });
    it('should remove all callbacks if no callback passed in', () => {
      const nameSpace = 'testNameSpace';
      const event = 'testEvent';
      const callback = jest.fn();
      const otherCallback = jest.fn();
      const testData = {
        [event]: [callback, otherCallback],
      };
      mediator.__messageHandlers[nameSpace] = testData;
      mediator.removeMessageHandler({ event, nameSpace });
      expect(mediator.__messageHandlers).toEqual({
        [nameSpace]: {
          [event]: [],
        },
      });
    });
  });
});
