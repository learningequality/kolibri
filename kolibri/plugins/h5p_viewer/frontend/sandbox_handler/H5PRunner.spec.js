import { TextEncoder, TextDecoder } from 'node:util';

import xhrMock from 'xhr-mock';
import { zipSync, strToU8 } from 'fflate';
import H5PShim from './H5PShim';
import H5PRunner from './H5PRunner';

global.TextEncoder = TextEncoder;
global.TextDecoder = TextDecoder;
global.URL.createObjectURL = blob => `blob:size-${blob.size}`;

const CONTENT_ID = '1234567890';
const STORAGE_URL = '/content/storage/abc.h5p';
const PEER_URL = STORAGE_URL + '?baseurl=http://192.168.1.2:8080/school/';
const CHECKSUM = 'abc';
const SUB_CONTENT_ID = '5f9c1a2e-8b3d-4c7a-9e21-6d4f0b8a3c55';
const OTHER_CHECKSUM = 'def';
const archive = zipSync({
  'h5p.json': strToU8(
    JSON.stringify({
      mainLibrary: 'H5P.Foo',
      preloadedDependencies: [{ machineName: 'H5P.Foo', majorVersion: 1, minorVersion: 0 }],
    }),
  ),
  'H5P.Foo-1.0/library.json': strToU8('{}'),
  'content/content.json': strToU8('{}'),
  'content/my clip.mp4': new Uint8Array(600 * 1024),
  'content/my%20clip.mp4': new Uint8Array(600 * 1024),
});

function dispatchScriptEvent(hostDocument, type = 'load') {
  const observer = new MutationObserver(() => {
    const script = hostDocument.querySelector('script');
    if (script) {
      observer.disconnect();
      script.dispatchEvent(new Event(type));
    }
  });
  observer.observe(hostDocument, { childList: true, subtree: true });
}

describe('H5PRunner', () => {
  let iframe;
  let runner;
  let loadTimer;
  let previousUrl;

  beforeEach(() => {
    previousUrl = window.location.href;
    xhrMock.setup();
    jest.spyOn(console, 'debug').mockImplementation();
    iframe = document.createElement('iframe');
    document.body.appendChild(iframe);
    runner = new H5PRunner({ stateUpdated: jest.fn() });
  });

  afterEach(() => {
    clearInterval(loadTimer);
    xhrMock.teardown();
    iframe.remove();
    jest.restoreAllMocks();
    window.history.replaceState({}, '', previousUrl);
  });

  function serveArchive(storageUrl) {
    const url = new URL(storageUrl, window.location);
    url.search = url.searchParams.toString();
    xhrMock.get(url.pathname + url.search, (req, res) =>
      res.status(200).header('Content-Length', String(archive.length)).body(archive.buffer),
    );
  }

  function start() {
    return runner.init(iframe, STORAGE_URL);
  }

  function startWithFrameLoad() {
    const dispatchLoad = () => {
      iframe.dispatchEvent(new Event('load'));
      iframe.dispatchEvent(new Event('load'));
    };
    loadTimer = setInterval(dispatchLoad, 10);
    return start().finally(() => clearInterval(loadTimer));
  }

  async function startWithStubH5P(storageUrl, checksum = CHECKSUM) {
    serveArchive(storageUrl);
    window.history.pushState({}, '', '/content/static/sandbox/sandbox.html');
    const H5P = {
      init: jest.fn(),
      instances: [],
      ContentType: () => function () {},
      XAPIEvent: function () {},
      externalDispatcher: { on: jest.fn() },
    };
    const hostPage = { H5P, document: document.implementation.createHTMLDocument() };
    Object.defineProperty(iframe, 'contentWindow', { get: () => hostPage });
    Object.defineProperty(iframe, 'contentDocument', {
      get: () => ({ readyState: 'complete', URL: 'http://localhost/h5p/h5p.html' }),
    });
    const mediator = { registerMessageHandler: jest.fn(), sendMessage: jest.fn() };
    const shim = new H5PShim(mediator);
    runner = new H5PRunner(shim);
    shim.setRunner(runner);
    shim.initialize(hostPage, { contentNamespace: checksum });
    dispatchScriptEvent(hostPage.document);
    await runner.init(iframe, storageUrl);
    return { H5P, shim, mediator };
  }

  describe('init', () => {
    beforeEach(() => serveArchive(STORAGE_URL));

    it('fails when the host page loads without H5P', async () => {
      const init = startWithFrameLoad();

      await expect(init).rejects.toThrow('H5P');
    });

    it('fails when the host page had already loaded without H5P', async () => {
      Object.defineProperty(iframe, 'contentDocument', {
        get: () => ({ readyState: 'complete', URL: 'http://localhost/h5p/h5p.html' }),
      });
      Object.defineProperty(iframe, 'contentWindow', { get: () => ({}) });

      await expect(start()).rejects.toThrow('H5P');
    });

    it('starts H5P once, however many times the host page loads', async () => {
      const H5P = {
        init: jest.fn(),
        instances: [],
        ContentType: jest.fn(),
        XAPIEvent: function () {},
        externalDispatcher: { on: jest.fn() },
      };
      const hostPage = { document: document.implementation.createHTMLDocument() };
      Object.defineProperty(iframe, 'contentWindow', { get: () => hostPage });
      Object.defineProperty(iframe, 'contentDocument', {
        get: () => {
          setTimeout(() => iframe.dispatchEvent(new Event('load')), 0);
          return { readyState: 'complete', URL: 'about:blank' };
        },
      });
      iframe.addEventListener('load', () => (hostPage.H5P = H5P), { once: true });
      dispatchScriptEvent(hostPage.document);
      await start();
      iframe.dispatchEvent(new Event('load'));

      expect(H5P.init).toHaveBeenCalledTimes(1);
    });

    it('fails when the integration script fails to load', async () => {
      const H5P = {
        init: jest.fn(),
        ContentType: jest.fn(),
        XAPIEvent: function () {},
        externalDispatcher: { on: jest.fn() },
      };
      const hostPage = { H5P, document: document.implementation.createHTMLDocument() };
      Object.defineProperty(iframe, 'contentWindow', { get: () => hostPage });
      dispatchScriptEvent(hostPage.document, 'error');
      const init = startWithFrameLoad();

      await expect(init).rejects.toThrow('Failed to load');
      expect(H5P.init).not.toHaveBeenCalled();
    });

    it('fails when H5P throws while starting', async () => {
      const failure = new Error('unsupported library');
      const H5P = {
        init: jest.fn(() => {
          throw failure;
        }),
        ContentType: jest.fn(),
        XAPIEvent: function () {},
        externalDispatcher: { on: jest.fn() },
      };
      const hostPage = { H5P, document: document.implementation.createHTMLDocument() };
      Object.defineProperty(iframe, 'contentWindow', { get: () => hostPage });
      dispatchScriptEvent(hostPage.document);
      const init = startWithFrameLoad();

      await expect(init).rejects.toBe(failure);
    });
  });

  describe.each([
    [STORAGE_URL, 'http://kolibri.time/content/zipcontent/abc.h5p'],
    [
      PEER_URL,
      'http://kolibri.time/content/zipcontent/http%3A%2F%2F192.168.1.2%3A8080%2Fschool%2F/abc.h5p',
    ],
  ])('archive paths for %s', (storageUrl, archiveRoot) => {
    let H5P;
    beforeEach(async () => {
      ({ H5P } = await startWithStubH5P(storageUrl));
    });

    it('serves large media from the archive', () => {
      expect(new URL(H5P.getPath('my clip.mp4')).href).toBe(archiveRoot + '/content/my%20clip.mp4');
    });

    it('serves large media whose name holds a percent escape from the archive', () => {
      expect(new URL(H5P.getPath('my%20clip.mp4')).href).toBe(
        archiveRoot + '/content/my%2520clip.mp4',
      );
    });

    it('serves the content directory from the archive', () => {
      expect(H5P.getContentPath()).toBe(archiveRoot + '/content');
    });

    it('falls back to the archive for library files', () => {
      const ContentType = H5P.ContentType(true);
      const instance = new ContentType();
      instance.libraryInfo = { versionedNameNoSpaces: 'H5P.Foo-1.0' };
      expect(instance.getLibraryFilePath('')).toBe(archiveRoot + '/H5P.Foo-1.0/');
    });

    it('sets the integration library root to the archive', () => {
      expect(iframe.contentWindow.H5PIntegration.urlLibraries).toBe(archiveRoot);
    });
  });

  describe('user data', () => {
    let H5P;
    let shim;
    let mediator;

    beforeEach(async () => {
      ({ H5P, shim, mediator } = await startWithStubH5P(STORAGE_URL));
    });

    async function reopen(previousShim, checksum) {
      const saved = JSON.parse(JSON.stringify(previousShim.data));
      iframe.remove();
      iframe = document.createElement('iframe');
      document.body.appendChild(iframe);
      const reopened = await startWithStubH5P(STORAGE_URL, checksum);
      reopened.shim.setData(saved);
      return reopened;
    }

    it.each([
      [
        'parsed, before getUserData returns',
        '{"answers":[null,[{"x":1,"dz":0}]]}',
        [undefined, { answers: [null, [{ x: 1, dz: 0 }]] }],
      ],
      ['undefined when nothing is saved', undefined, [undefined, undefined]],
      ['null for reset state', 'RESET', [undefined, null]],
      ['an error for unparseable state', '{not json', [expect.any(Error)]],
    ])('hands H5P saved state %s', (_, state, expectedArgs) => {
      shim.setData({ 0: { state } });
      const done = jest.fn();

      H5P.getUserData(CONTENT_ID, 'state', done);

      expect(done).toHaveBeenCalledTimes(1);
      expect(done).toHaveBeenCalledWith(...expectedArgs);
    });

    it('sends unchanged state to Kolibri only once', () => {
      H5P.setUserData(CONTENT_ID, 'state', { answers: [1] });
      H5P.setUserData(CONTENT_ID, 'state', { answers: [1] });

      expect(mediator.sendMessage).toHaveBeenCalledTimes(1);
    });

    it.each([
      ['restores state saved against the same file', CHECKSUM, true, 0, { answers: [1] }],
      ['starts fresh from state saved against another file', OTHER_CHECKSUM, true, 0, undefined],
      [
        'starts fresh from sub-content state saved against another file',
        OTHER_CHECKSUM,
        true,
        SUB_CONTENT_ID,
        undefined,
      ],
      [
        'keeps state saved without deleteOnChange across files',
        OTHER_CHECKSUM,
        false,
        0,
        { answers: [1] },
      ],
    ])('%s', async (_, reopenedChecksum, deleteOnChange, subContentId, expected) => {
      H5P.setUserData(CONTENT_ID, 'state', { answers: [1] }, { deleteOnChange, subContentId });
      const reopened = await reopen(shim, reopenedChecksum);
      const done = jest.fn();

      reopened.H5P.getUserData(CONTENT_ID, 'state', done, subContentId);

      expect(done).toHaveBeenCalledWith(undefined, expected);
    });

    it('restores unchanged state re-saved against a new file', async () => {
      const oldFile = await reopen(shim, OTHER_CHECKSUM);
      oldFile.H5P.setUserData(CONTENT_ID, 'state', { answers: [1] }, { deleteOnChange: true });
      const newFile = await reopen(oldFile.shim, CHECKSUM);
      newFile.H5P.setUserData(CONTENT_ID, 'state', { answers: [1] }, { deleteOnChange: true });
      const reopened = await reopen(newFile.shim, CHECKSUM);
      const done = jest.fn();

      reopened.H5P.getUserData(CONTENT_ID, 'state', done);

      expect(done).toHaveBeenCalledWith(undefined, { answers: [1] });
    });

    it('keeps state re-saved without deleteOnChange across files', async () => {
      H5P.setUserData(CONTENT_ID, 'state', { answers: [1] }, { deleteOnChange: true });
      H5P.setUserData(CONTENT_ID, 'state', { answers: [1] });
      const reopened = await reopen(shim, OTHER_CHECKSUM);
      const done = jest.fn();

      reopened.H5P.getUserData(CONTENT_ID, 'state', done);

      expect(done).toHaveBeenCalledWith(undefined, { answers: [1] });
    });

    it('removes deleted state and the checksum it was saved against', () => {
      H5P.setUserData(CONTENT_ID, 'state', { answers: [1] }, { deleteOnChange: true });

      H5P.deleteUserData(CONTENT_ID, 'state');

      const [{ data }] = mediator.sendMessage.mock.lastCall;
      expect(data.state).toEqual({ 0: {}, savedAgainst: { 0: {} } });
    });
  });
});
