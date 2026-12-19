import { Buffer } from 'node:buffer';
import { TextEncoder, TextDecoder } from 'node:util';

import xhrMock from 'xhr-mock';
import { zipSync, strToU8 } from 'fflate';
import playerManifest from '../../bloom_build/bloom_build.json';
import BloomRunner from './BloomRunner';

// jsdom provides neither TextEncoder, TextDecoder nor URL.createObjectURL
global.TextEncoder = TextEncoder;
global.TextDecoder = TextDecoder;

const blobs = new Map();
let nextBlobId = 0;
global.URL.createObjectURL = blob => {
  const url = `blob:test-${nextBlobId++}`;
  blobs.set(url, blob);
  return url;
};
global.URL.revokeObjectURL = url => blobs.delete(url);

function readBlob(url, read = 'readAsText') {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader[read](blobs.get(url));
  });
}

async function readBlobBytes(url) {
  return Buffer.from(await readBlob(url, 'readAsArrayBuffer'));
}

async function expectNoBlobsContaining(...markers) {
  const blobContents = (await Promise.all(Array.from(blobs.keys(), url => readBlob(url)))).join(
    '\n',
  );
  for (const marker of markers) {
    expect(blobContents).not.toContain(marker);
  }
}

async function playerDocument(iframe) {
  const html = await readBlob(new URL(iframe.src).searchParams.get('url'));
  const book = new DOMParser().parseFromString(html, 'text/html');
  return {
    head: document.importNode(book.head, true),
    body: document.importNode(book.body, true),
  };
}

const BOOK_PATH = '/content/storage/abc.bloompub';
const ZIPCONTENT_URL = new URL('../../zipcontent/abc.bloompub', window.location).href;

const HTM_NAME = 'book.htm';

function packBook(files, options) {
  return zipSync(
    Object.fromEntries(Object.entries(files).map(([name, content]) => [name, strToU8(content)])),
    options,
  );
}

function serveBook(files, storageUrl = BOOK_PATH) {
  const zipData = packBook(files);
  const url = new URL(storageUrl, window.location);
  url.search = url.searchParams.toString();
  xhrMock.get(url.pathname + url.search, (req, res) =>
    res
      .status(200)
      .header('Content-Type', 'application/zip')
      .header('Content-Length', zipData.length.toString())
      .body(zipData.buffer),
  );
}

function serveRangeBackedActivity(src, activityFiles) {
  const files = {
    [HTM_NAME]: bookHtm(`<div data-activity="iframe"><iframe src="${src}"></iframe></div>`),
    'meta.json': '{}',
    'padding.mp4': fileOfSize(3 * 1024 * 1024),
    ...activityFiles,
    'trailing.mp4': fileOfSize(3 * 1024 * 1024),
  };
  const zipData = packBook(files, { level: 0 });
  const zipBytes = Buffer.from(zipData.buffer, zipData.byteOffset, zipData.byteLength);
  const activityRanges = Object.values(activityFiles).map(content => {
    const offset = zipBytes.indexOf(content);
    expect(offset).toBeGreaterThanOrEqual(0);
    return [offset, offset + Buffer.byteLength(content)];
  });
  const rangeDownload = jest.fn();
  xhrMock.get(BOOK_PATH, (req, res) => {
    const range = req.header('Range');
    if (!range) {
      return res.status(200).header('Content-Length', String(zipData.length)).body(zipData.buffer);
    }
    const [start, end] = range.slice('bytes='.length).split('-').map(Number);
    rangeDownload(start, end + 1);
    const body = zipData.slice(start, end + 1);
    return res
      .status(206)
      .header('Content-Range', `bytes ${start}-${end}/${zipData.length}`)
      .header('Content-Length', String(body.length))
      .body(body.buffer);
  });
  return { rangeDownload, activityRanges };
}

function bookHtm(body) {
  return `<!DOCTYPE html><html><head></head><body>${body}</body></html>`;
}

async function loadBook(body, files, htmName = HTM_NAME, storageUrl = BOOK_PATH) {
  serveBook({ [htmName]: bookHtm(body), 'meta.json': '{}', ...files }, storageUrl);
  const runner = new BloomRunner();
  const iframe = document.createElement('iframe');
  await runner.init(iframe, storageUrl);
  return (await playerDocument(iframe)).body;
}

function fileOfSize(size) {
  return 'x'.repeat(size);
}

describe('BloomRunner', () => {
  beforeEach(() => {
    xhrMock.setup();
  });

  afterEach(() => {
    blobs.clear();
    xhrMock.teardown();
  });

  describe('large media', () => {
    const previousUrl = window.location.href;

    afterEach(() => {
      window.history.replaceState({}, '', previousUrl);
    });

    it.each([
      [
        BOOK_PATH,
        '/content/static/sandbox/sandbox.html',
        'http://kolibri.time/content/zipcontent/abc.bloompub',
      ],
      [
        `/school${BOOK_PATH}?baseurl=&baseurl=http://192.168.1.2:8080/`,
        '/school/content/static/sandbox/sandbox.html',
        'http://kolibri.time/school/content/zipcontent/http%3A%2F%2F192.168.1.2%3A8080%2F/abc.bloompub',
      ],
    ])(
      'points activities, video, narration and background audio for %s at zipcontent',
      async (storageUrl, sandboxPath, zipcontentUrl) => {
        window.history.pushState({}, '', sandboxPath);
        const dom = await loadBook(
          '<div class="bloom-page" data-backgroundaudio="tune.mp3">' +
            '<iframe src="activity.html"></iframe>' +
            '<span id="s1" class="audio-sentence">Hi</span>' +
            '<video src="video/my%20clip.mp4"></video>' +
            '<video><source src="video/my%20clip.mp4"></video></div>',
          {
            'activity.html': bookHtm('Activity'),
            'video/my clip.mp4': fileOfSize(600 * 1024),
            'audio/s1.mp3': fileOfSize(600 * 1024),
            'audio/tune.mp3': fileOfSize(600 * 1024),
          },
          HTM_NAME,
          storageUrl,
        );

        const videoUrl = `${zipcontentUrl}/video/my%20clip.mp4`;
        const sentence = dom.querySelector('.audio-sentence');
        expect(dom.querySelector('iframe')).toHaveAttribute(
          'src',
          `${zipcontentUrl}/activity.html`,
        );
        expect(dom.querySelector('video[src]')).toHaveAttribute('src', videoUrl);
        expect(dom.querySelector('source')).toHaveAttribute('src', videoUrl);
        expect(sentence).toHaveAttribute('id', 's1');
        expect(sentence).toHaveAttribute('data-audio-src', `${zipcontentUrl}/audio/s1.mp3`);
        expect(dom.querySelector('.bloom-page')).toHaveAttribute(
          'data-backgroundaudio',
          `${zipcontentUrl}/audio/tune.mp3`,
        );
      },
    );
  });

  describe('init', () => {
    const META_JSON = '{"title":"A book"}';
    const BOOK_TEXT = 'Book content';

    beforeEach(() => {
      serveBook({ [HTM_NAME]: bookHtm(`<p>${BOOK_TEXT}</p>`), 'meta.json': META_JSON });
    });

    it('starts the player on the book, whatever the frame is showing', async () => {
      // The player replaces the frame's document, so there is nothing to wait for.
      const runner = new BloomRunner();
      const iframe = document.createElement('iframe');

      await runner.init(iframe, BOOK_PATH);

      const [path, query] = iframe.getAttribute('src').split('?');
      const params = new URLSearchParams(query);
      expect(path).toBe(`../bloom/${playerManifest.filename}`);
      expect((await playerDocument(iframe)).body.querySelector('p')).toHaveTextContent(BOOK_TEXT);
      expect(await readBlob(params.get('metaJsonUrl'))).toBe(META_JSON);
    });

    it('rejects when starting the player throws', async () => {
      const failure = new Error('navigation blocked');
      const iframe = {
        set src(value) {
          throw failure;
        },
      };

      await expect(new BloomRunner().init(iframe, BOOK_PATH)).rejects.toBe(failure);
    });
  });

  describe('stylesheet links in the book', () => {
    it('keeps the href the book gave each replaced link in data-original-href', async () => {
      const stylesheet = 'body { margin: 0; }';
      serveBook({
        [HTM_NAME]:
          '<!DOCTYPE html><html><head>' +
          '<link rel="stylesheet" type="text/css" href="defaultLangStyles.css">' +
          '<link rel="stylesheet" type="text/css" href="missing.css">' +
          '</head><body></body></html>',
        'meta.json': '{}',
        'defaultLangStyles.css': stylesheet,
      });
      const iframe = document.createElement('iframe');
      await new BloomRunner().init(iframe, BOOK_PATH);
      const [replaced, missing] = (await playerDocument(iframe)).head.querySelectorAll('link');

      expect(await readBlob(replaced.getAttribute('href'))).toBe(stylesheet);
      expect(replaced).toHaveAttribute('data-original-href', 'defaultLangStyles.css');
      expect(missing).toHaveAttribute('href', 'missing.css');
      expect(missing).not.toHaveAttribute('data-original-href');
    });
  });

  it('loads a <style> block asset whose filename contains an ampersand', async () => {
    serveBook({
      [HTM_NAME]:
        '<!DOCTYPE html><html><head>' +
        '<style>.a { background: url("images/a&b.png") }</style>' +
        '</head><body></body></html>',
      'meta.json': '{}',
      'images/a&b.png': 'image',
    });
    const iframe = document.createElement('iframe');
    await new BloomRunner().init(iframe, BOOK_PATH);
    const style = (await playerDocument(iframe)).head.querySelector('style').textContent;
    const blobUrl = style.match(/url\("([^"]+)"\)/)[1];
    expect(await readBlob(blobUrl)).toBe('image');
  });

  describe('book selection', () => {
    it('falls back to the first .htm file when root index.htm is absent', async () => {
      serveBook({
        'preface.html': bookHtm('<p>Preface</p>'),
        'pages/book.htm': bookHtm('<p>Book</p>'),
        'helper.htm': bookHtm('<iframe src="pages/book.htm"></iframe><p>Helper</p>'),
        'meta.json': '{}',
      });
      const iframe = document.createElement('iframe');
      await new BloomRunner().init(iframe, BOOK_PATH);
      expect((await playerDocument(iframe)).body.querySelector('p')).toHaveTextContent('Book');
    });

    it('rejects an archive without an .htm book', async () => {
      serveBook({ 'notes.txt': 'Not a book', 'meta.json': '{}' });
      const iframe = document.createElement('iframe');
      await expect(new BloomRunner().init(iframe, BOOK_PATH)).rejects.toThrow(
        'No .htm book found in the Bloom archive',
      );
    });

    it('selects the canonical book when an activity precedes it in the archive', async () => {
      serveBook({
        'activities/index.htm': bookHtm('<p>Activity</p>'),
        'index.htm': bookHtm('<p>Book</p><iframe src="activities/index.htm"></iframe>'),
        'meta.json': '{}',
      });
      const runner = new BloomRunner();
      const iframe = document.createElement('iframe');
      await runner.init(iframe, BOOK_PATH);
      const { body } = await playerDocument(iframe);
      expect(body.querySelector('p')).toHaveTextContent('Book');
      expect(body.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/activities/index.htm`,
      );
    });
  });

  describe('iframe references in the book', () => {
    it.each([
      ['#fallback', '#fallback'],
      ['book.htm', ''],
    ])('rewrites a self reference %s to the book in zipcontent', async (src, hash) => {
      const dom = await loadBook(`<iframe src="${src}"></iframe>`, {});
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/book.htm${hash}`,
      );
    });

    it('clamps parent paths to the archive root', async () => {
      const activityText = 'Clamped activity';
      const dom = await loadBook('<iframe src="../activity.html?mode=1#slide"></iframe>', {
        'activity.html': bookHtm(activityText),
      });
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/activity.html?mode=1#slide`,
      );
      await expectNoBlobsContaining(activityText);
    });

    it('preserves a nonbreaking space at the start of an activity filename', async () => {
      const dom = await loadBook('<iframe src=" &nbsp;activity.html "></iframe>', {
        '\u00a0activity.html': bookHtm('Activity'),
      });
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/%C2%A0activity.html`,
      );
    });

    it.each(['html', 'htm'])(
      'loads an encoded .%s activity from zipcontent without creating activity blobs',
      async extension => {
        const src = `activities/Los%20colores/index.${extension}`;
        const activityText = 'Activity content';
        const script = 'startActivity();';
        const activityFiles = {
          [`activities/Los colores/index.${extension}`]: `<p>${activityText}</p><script src="player.js"></script>`,
          'activities/Los colores/player.js': script,
        };
        const { rangeDownload, activityRanges } = serveRangeBackedActivity(src, activityFiles);
        const iframe = document.createElement('iframe');
        await new BloomRunner().init(iframe, BOOK_PATH);

        expect((await playerDocument(iframe)).body.querySelector('iframe')).toHaveAttribute(
          'src',
          `${ZIPCONTENT_URL}/${src}`,
        );
        expect(rangeDownload).toHaveBeenCalled();
        const readsActivity = rangeDownload.mock.calls.some(([start, end]) =>
          activityRanges.some(
            ([activityStart, activityEnd]) => start < activityEnd && end > activityStart,
          ),
        );
        expect(readsActivity).toBe(false);
        await expectNoBlobsContaining(activityText, script);
      },
    );

    it('does not create activity blobs when the book is downloaded in full', async () => {
      const src = 'activities/index.html';
      const script = 'startActivity();';
      const activityText = 'Activity content';
      const dom = await loadBook(`<iframe src="${src}"></iframe>`, {
        [src]: `<p>${activityText}</p><script src="player.js"></script>`,
        'activities/player.js': script,
      });

      expect(dom.querySelector('iframe')).toHaveAttribute('src', `${ZIPCONTENT_URL}/${src}`);
      await expectNoBlobsContaining(activityText, script);
    });

    it('points every activity iframe at its own zipcontent URL', async () => {
      const dom = await loadBook(
        '<iframe src="one.html"></iframe><iframe src="two.html"></iframe>',
        {
          'one.html': bookHtm('First activity'),
          'two.html': bookHtm('Second activity'),
        },
      );
      expect(
        Array.from(dom.querySelectorAll('iframe'), frame => frame.getAttribute('src')),
      ).toEqual([`${ZIPCONTENT_URL}/one.html`, `${ZIPCONTENT_URL}/two.html`]);
    });

    it.each([
      'activities/Los%20colores/index.html',
      'activities%2FLos%20colores%2findex.html',
      'activities%5Cindex.html',
      'activities//index.html',
    ])('resolves a root-relative URL without decoding %s', async path => {
      const dom = await loadBook(
        `<iframe src="/${path}?mode=1%2F2#slide"></iframe>`,
        {},
        'pages/book.htm',
      );
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/${path}?mode=1%2F2#slide`,
      );
    });

    it.each(['appendix.html', 'appendix.htm'])('keeps iframe content in %s offline', async name => {
      const panel = 'Offline panel';
      const dom = await loadBook(`<object data="${name}" type="text/html"></object>`, {
        [name]: bookHtm('<iframe src="panel.html"></iframe>'),
        'panel.html': bookHtm(`<p>${panel}</p>`),
      });
      const attachment = new DOMParser().parseFromString(
        await readBlob(dom.querySelector('object').getAttribute('data')),
        'text/html',
      );
      const src = attachment.querySelector('iframe').getAttribute('src');
      expect(blobs.has(src)).toBe(true);
      expect(await readBlob(src)).toContain(panel);
    });

    it('encodes reserved characters in the book directory', async () => {
      const dom = await loadBook('<iframe src="activity.html"></iframe>', {}, 'pages#1/book.htm');
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/pages%231/activity.html`,
      );
    });

    it.each([
      ['a', 'href'],
      ['object', 'data'],
    ])('keeps shared %s dependencies', async (tag, attribute) => {
      const dom = await loadBook(
        `<iframe src="image.png"></iframe><${tag} ${attribute}="image.png"></${tag}>`,
        { 'image.png': fileOfSize(19) },
      );
      expect(await readBlob(dom.querySelector(tag).getAttribute(attribute))).toBe(fileOfSize(19));
      expect(dom.querySelector('iframe')).toHaveAttribute('src', `${ZIPCONTENT_URL}/image.png`);
    });

    it('preserves an invalid iframe source without breaking book loading', async () => {
      const dom = await loadBook('<iframe src="http://["></iframe><p>Book</p>', {});
      expect(dom.querySelector('iframe')).toHaveAttribute('src', 'http://[');
      expect(dom.querySelector('p')).toHaveTextContent('Book');
    });

    it.each([
      ['', ''],
      [' &#9; ', ' \t '],
    ])('preserves blank iframe sources (%j)', async (markup, src) => {
      const dom = await loadBook(`<iframe src="${markup}"></iframe>`, {});
      expect(dom.querySelector('iframe')).toHaveAttribute('src', src);
    });

    it.each([
      ['https://example.org/a.html', 'https://example.org/a.html'],
      [
        `${window.location.protocol}//archive.invalid/a.html`,
        `${window.location.protocol}//archive.invalid/a.html`,
      ],
      [
        `${window.location.protocol}//example.org/a.html`,
        `${window.location.protocol}//example.org/a.html`,
      ],
      ['//example.org/a.html', `${window.location.protocol}//example.org/a.html`],
    ])('preserves external iframe URL %s', async (src, expected) => {
      const dom = await loadBook(`<iframe src="${src}"></iframe>`, {
        'a.html': bookHtm('Local activity'),
      });
      expect(dom.querySelector('iframe')).toHaveAttribute('src', expected);
      await expectNoBlobsContaining('Local activity');
    });

    it('resolves same-scheme relative iframe URLs against the book location', async () => {
      const dom = await loadBook(
        `<iframe src="${window.location.protocol}activity.html?lang=es"></iframe>`,
        { 'pages/activity.html': bookHtm('Activity') },
        'pages/book.htm',
      );
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/pages/activity.html?lang=es`,
      );
    });

    it.each([
      ['activities:demo/index.html', 'activities:demo/index.html'],
      [' activities/index.html', '%20activities/index.html'],
    ])('resolves a same-scheme reference with path %s', async (path, expected) => {
      const dom = await loadBook(`<iframe src="${window.location.protocol}${path}"></iframe>`, {});
      expect(dom.querySelector('iframe')).toHaveAttribute('src', `${ZIPCONTENT_URL}/${expected}`);
    });

    it('treats an opposite-scheme shorthand iframe URL as external', async () => {
      const protocol = window.location.protocol === 'http:' ? 'https:' : 'http:';
      const dom = await loadBook(`<iframe src="${protocol}example.org/a.html"></iframe>`, {});
      expect(dom.querySelector('iframe')).toHaveAttribute('src', `${protocol}//example.org/a.html`);
    });

    it('resolves parent paths and query strings against the book location', async () => {
      const activityText = 'Query string activity';
      const dom = await loadBook(
        '<iframe src="../activity.html?lang=es"></iframe>',
        { 'pages/activity.html': bookHtm(activityText) },
        'pages/chapter/book.htm',
      );
      expect(dom.querySelector('iframe')).toHaveAttribute(
        'src',
        `${ZIPCONTENT_URL}/pages/activity.html?lang=es`,
      );
      await expectNoBlobsContaining(activityText);
    });
  });

  describe('audio references in the book', () => {
    const recording = 'Narración';

    it('keeps narration ids and points data-audio-src at the extracted recording', async () => {
      const dom = await loadBook('<span id="s1" class="audio-sentence">Hi</span>', {
        'audio/s1.mp3': recording,
      });

      const sentence = dom.querySelector('.audio-sentence');
      expect(sentence).toHaveAttribute('id', 's1');
      expect(await readBlobBytes(sentence.getAttribute('data-audio-src'))).toEqual(
        Buffer.from(recording),
      );
    });

    it('resolves the recording data-audio-src names', async () => {
      const dom = await loadBook(
        '<span id="s1" class="audio-sentence" data-audio-src="s1.opus">Hi</span>',
        { 'audio/s1.opus': recording, 'audio/s1.mp3': 'Wrong file' },
      );

      expect(
        await readBlobBytes(dom.querySelector('.audio-sentence').getAttribute('data-audio-src')),
      ).toEqual(Buffer.from(recording));
    });

    it.each(['data-backgroundaudio', 'data-sound', 'data-correct-sound', 'data-wrong-sound'])(
      'points %s at the extracted file',
      async attribute => {
        const dom = await loadBook(`<div class="bloom-page" ${attribute}="tune.mp3"></div>`, {
          'audio/tune.mp3': recording,
        });

        expect(
          await readBlobBytes(dom.querySelector('.bloom-page').getAttribute(attribute)),
        ).toEqual(Buffer.from(recording));
      },
    );

    it('leaves the attributes alone when the audio file is missing', async () => {
      const dom = await loadBook(
        '<div class="bloom-page" data-backgroundaudio="tune.mp3">' +
          '<span id="s1" class="audio-sentence" data-audio-src="s1.opus">Hi</span></div>',
        {},
      );

      expect(dom.querySelector('.audio-sentence')).toHaveAttribute('data-audio-src', 's1.opus');
      expect(dom.querySelector('.bloom-page')).toHaveAttribute('data-backgroundaudio', 'tune.mp3');
    });

    it('adds no data-audio-src when the narration file is missing', async () => {
      const dom = await loadBook('<span id="s1" class="audio-sentence">Hi</span>', {});

      expect(dom.querySelector('.audio-sentence')).not.toHaveAttribute('data-audio-src');
    });
  });
});
