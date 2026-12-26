import SandboxHandler from '../src/SandboxHandler';
import SandboxShim from '../src/SandboxShim';
import { events, nameSpace } from '../src/base';
import { createMediator, destroyMediators } from './__fixtures__/mediators';

class TestShim extends SandboxShim {
  static shimName = 'testShim';
}

class AnotherShim extends SandboxShim {
  static shimName = 'anotherShim';
}

class MultiShimHandler extends SandboxHandler {
  static shims = [TestShim, AnotherShim];
  async init() {}
}

class BaseShimsHandler extends SandboxHandler {
  async init() {}
}

describe('SandboxHandler', () => {
  afterEach(destroyMediators);

  describe('constructor', () => {
    it('should register only once its subclass is fully constructed', () => {
      class FieldHandler extends SandboxHandler {
        static shims = [TestShim];
        constructor(sandbox) {
          super(sandbox);
          this.ready = true;
        }
        async init() {}
      }
      let readyWhenRegistered;
      const mockSandbox = {
        mediator: { registerMessageHandler: jest.fn(), sendMessage: jest.fn() },
        registerHandler: jest.fn(handler => {
          readyWhenRegistered = handler.ready;
        }),
      };

      window.sandbox = mockSandbox;

      try {
        FieldHandler.register();
      } finally {
        delete window.sandbox;
      }

      expect(mockSandbox.registerHandler).toHaveBeenCalledWith(expect.any(FieldHandler));
      expect(readyWhenRegistered).toBe(true);
    });

    it('should refuse to register without a sandbox environment', () => {
      expect(() => BaseShimsHandler.register()).toThrow(/sandbox environment/);
    });

    it('should give a handler the base shims alongside its own', () => {
      const handler = new MultiShimHandler({ mediator: createMediator(window) });

      expect(Object.keys(handler.shims).sort()).toEqual(
        ['anotherShim', 'cookie', 'indexedDB', 'localStorage', 'sessionStorage', 'testShim'].sort(),
      );
    });

    it('should not give a handler the Kolibri data API by default', () => {
      const handler = new BaseShimsHandler({ mediator: createMediator(window) });

      expect(handler.shims).not.toHaveProperty('kolibri');
    });
  });

  describe('setData', () => {
    it('should route each namespace to the shim that owns it', () => {
      const handler = new MultiShimHandler({ mediator: createMediator(window) });

      handler.setData({ testShim: { a: 1 } });

      expect(handler.shims.testShim.data).toEqual({ a: 1 });
      expect(handler.shims.anotherShim.data).toEqual({});
    });

    it('should drop an unrecognised namespace without disturbing the others', () => {
      const handler = new MultiShimHandler({ mediator: createMediator(window) });

      expect(() => handler.setData({ goneShim: { a: 1 }, testShim: { b: 2 } })).not.toThrow();

      expect(handler.shims.testShim.data).toEqual({ b: 2 });
    });
  });

  describe('setUserData', () => {
    it('should propagate the user data to every shim', () => {
      const handler = new MultiShimHandler({ mediator: createMediator(window) });

      handler.setUserData({ userId: 'abc' });

      for (const shim of Object.values(handler.shims)) {
        expect(shim.userData).toEqual({ userId: 'abc' });
      }
    });
  });

  describe('setNow', () => {
    it('should put every shim on the server clock', () => {
      jest.useFakeTimers({ now: 0 });
      try {
        const mockSandbox = {
          mediator: { registerMessageHandler: jest.fn(), sendMessage: jest.fn() },
          registerHandler: jest.fn(),
        };
        const handler = new MultiShimHandler(mockSandbox);

        handler.setNow(5000);

        const clocks = Object.values(handler.shims).map(shim => shim.__now().getTime());
        expect(clocks).toEqual(clocks.map(() => 5000));
      } finally {
        jest.useRealTimers();
      }
    });
  });

  describe('getProgress', () => {
    it('should report the progress the restored state gives', () => {
      class ScoredShim extends SandboxShim {
        static shimName = 'scoredShim';
        getProgress() {
          return this.data.score ?? null;
        }
      }
      class ScoredHandler extends SandboxHandler {
        static shims = [TestShim, ScoredShim];
        async init() {}
      }
      const handler = new ScoredHandler({ mediator: createMediator(window) });

      expect(handler.getProgress()).toBeNull();

      handler.setData({ scoredShim: { score: 0.5 } });

      expect(handler.getProgress()).toBe(0.5);

      handler.setData({ scoredShim: { score: 0 } });

      expect(handler.getProgress()).toBe(0);
    });
  });

  describe('_initializeShims', () => {
    // Shims must install unconditionally and resolve backing state at access
    // time. One that returns early leaves content silently unshimmed, and the
    // failure only surfaces later as the content misbehaving.
    it('installs every base shim given no backing data', () => {
      const mockSandbox = {
        mediator: { registerMessageHandler: jest.fn(), sendMessage: jest.fn() },
        registerHandler: jest.fn(),
      };
      const handler = new BaseShimsHandler(mockSandbox);
      const contentWindow = { document: {} };

      handler._initializeShims(contentWindow);

      // Every shim installs itself under its own shimName, on the window or
      // (for cookie) the document.
      const missing = Object.keys(handler.shims).filter(
        shimName => !(shimName in contentWindow) && !(shimName in contentWindow.document),
      );
      expect(missing).toEqual([]);
    });

    class NamespacedShim extends SandboxShim {
      static shimName = 'namespacedShim';
      initialize(contentWindow, { contentNamespace, version }) {
        contentWindow.namespacedShim = { contentNamespace, version };
      }
    }

    class NamespacedHandler extends SandboxHandler {
      static shims = [NamespacedShim];
      async init() {}
    }

    class FailingShim extends SandboxShim {
      static shimName = 'failingShim';
      initialize() {
        throw new Error('nope');
      }
    }

    it("hands the sandbox's content namespace and version to its shims", () => {
      const handler = new NamespacedHandler({
        mediator: createMediator(window),
        contentNamespace: 'abc123',
        version: '0.20.0',
      });
      const originalIndexedDB = { open: jest.fn() };
      const contentWindow = { document: {}, indexedDB: originalIndexedDB };

      handler._initializeShims(contentWindow);
      contentWindow.indexedDB.open('mydb', 1);

      expect(originalIndexedDB.open).toHaveBeenCalledWith('abc123-mydb', 1);
      expect(contentWindow.namespacedShim).toEqual({
        contentNamespace: 'abc123',
        version: '0.20.0',
      });
    });

    it("rejects the previous content document's outstanding requests", async () => {
      const remote = { postMessage: jest.fn() };
      const handler = new MultiShimHandler({ mediator: createMediator(remote) });
      handler._initializeShims({ document: {} });
      const pending = handler.shims.testShim.request('lookup');

      handler._initializeShims({ document: {} });

      await expect(pending).rejects.toMatchObject({ status: 503 });
    });

    it('attempts every shim and then reports the ones that failed', () => {
      jest.spyOn(console, 'error').mockImplementation();
      class FailingHandler extends SandboxHandler {
        static shims = [FailingShim, NamespacedShim];
        async init() {}
      }
      const handler = new FailingHandler({ mediator: createMediator(window) });
      const contentWindow = { document: {} };

      expect(() => handler._initializeShims(contentWindow)).toThrow('failingShim');
      expect(contentWindow).toHaveProperty('namespacedShim');
    });

    it('logs but does not raise when a base shim fails', () => {
      const error = jest.spyOn(console, 'error').mockImplementation();
      const handler = new NamespacedHandler({ mediator: createMediator(window) });
      const contentWindow = { document: {} };
      Object.defineProperty(contentWindow, 'indexedDB', {
        get() {
          throw new Error('blocked');
        },
      });

      expect(() => handler._initializeShims(contentWindow)).not.toThrow();
      expect(contentWindow).toHaveProperty('namespacedShim');
      expect(error).toHaveBeenCalledWith('Failed to initialize shim indexedDB:', expect.any(Error));
    });
  });

  describe('requestFromHost', () => {
    it('should resolve with what the host answers to a handler request', async () => {
      const host = {
        postMessage: jest.fn((message, origin, [port]) => port.postMessage({ result: 'answer' })),
      };
      const handler = new BaseShimsHandler({ mediator: createMediator(host) });

      await expect(handler.requestFromHost({ paths: ['A/One'] })).resolves.toBe('answer');
      expect(host.postMessage.mock.calls[0][0]).toEqual({
        nameSpace,
        event: events.HANDLER_REQUESTED,
        data: { paths: ['A/One'] },
      });
    });
  });

  describe('messages to the host', () => {
    const file = { data: new Uint8Array([1]), mimetype: 'application/pdf', hasPrevious: true };

    it.each([
      ['reportShowing', ['A/Page'], events.NOW_SHOWING, 'A/Page'],
      ['renderFile', [file], events.RENDER_FILE, file],
      ['renderFile', [null], events.RENDER_FILE, null],
      ['setFileOverlay', [true], events.FILE_OVERLAY, true],
    ])('%s(%j) should post %s to the host', (method, args, event, data) => {
      const host = { postMessage: jest.fn() };
      const handler = new BaseShimsHandler({ mediator: createMediator(host) });

      handler[method](...args);

      expect(host.postMessage).toHaveBeenCalledWith(
        { nameSpace, event, data },
        window.location.origin,
      );
    });
  });
});
