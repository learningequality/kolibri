const { EventEmitter } = require('node:events');
const https = require('node:https');
const { coreFiles, coreModuleSource, download, purgeCss } = require('./downloadH5PVendor');

const stylesArray = `  public static $styles = array(
    'styles/h5p.css',
    'styles/h5p-confirmation-dialog.css',
    'styles/h5p-tooltip.css',
  );
`;

const scriptsArray = `  public static $scripts = array(
    'js/jquery.js',
    'js/h5p.js',
    'js/h5p-event-dispatcher.js',
    'js/request-queue.js',
    'js/h5p-action-bar.js',
    'js/h5p-tooltip.js',
  );
  public static $adminScripts = array(
    'js/jquery.js',
    'js/h5p-utils.js',
  );
`;

function classesPhp({ styles = stylesArray, scripts = scriptsArray } = {}) {
  return `<?php\nabstract class H5PCore {\n${styles}\n${scripts}}\n`;
}

describe('coreFiles', function () {
  it('returns upstream styles and scripts in order, without exclusions, resizer last', function () {
    expect(coreFiles(classesPhp())).toEqual({
      styles: ['styles/h5p.css', 'styles/h5p-confirmation-dialog.css', 'styles/h5p-tooltip.css'],
      scripts: [
        'js/h5p.js',
        'js/h5p-event-dispatcher.js',
        'js/h5p-tooltip.js',
        'js/h5p-resizer.js',
      ],
    });
  });
  it('throws naming $styles when that array is missing', function () {
    expect(() => coreFiles(classesPhp({ styles: '' }))).toThrow('$styles');
  });
  it('throws naming $scripts when that array is missing', function () {
    expect(() => coreFiles(classesPhp({ scripts: '' }))).toThrow('$scripts');
  });
  it('throws naming the array when it has no single-quoted entry', function () {
    expect(() => coreFiles(classesPhp({ styles: stylesArray.replace(/'/g, '"') }))).toThrow(
      '$styles',
    );
  });
  it('throws naming an excluded file that upstream no longer lists', function () {
    const scripts = scriptsArray.replace("    'js/request-queue.js',\n", '');
    expect(() => coreFiles(classesPhp({ scripts }))).toThrow('js/request-queue.js');
  });
});

describe('coreModuleSource', function () {
  it('imports the styles, then requires the scripts, in list order', function () {
    expect(
      coreModuleSource({
        styles: ['styles/h5p.css', 'styles/h5p-tooltip.css'],
        scripts: ['js/h5p.js', 'js/h5p-resizer.js'],
      }),
    ).toEqual(
      [
        "import './styles/h5p.css';",
        "import './styles/h5p-tooltip.css';",
        "require('./js/h5p.js');",
        "require('./js/h5p-resizer.js');",
        '',
      ].join('\n'),
    );
  });
});

describe('purgeCss', function () {
  it('drops hub rules and keeps the rest', async function () {
    const css = await purgeCss('.h5p-hub-client{color:red}.h5p-content{color:blue}');
    expect(css).not.toContain('h5p-hub-client');
    expect(css).toContain('.h5p-content');
  });
});

describe('download', function () {
  const URL = 'https://example.org/h5p.zip';

  function respond(statusCode, chunks) {
    jest.spyOn(https, 'get').mockImplementation((url, callback) => {
      const res = Object.assign(new EventEmitter(), { statusCode, resume: jest.fn() });
      callback(res);
      chunks.forEach(chunk => res.emit('data', Buffer.from(chunk)));
      res.emit('end');
      return new EventEmitter();
    });
  }

  afterEach(function () {
    jest.restoreAllMocks();
  });

  it('resolves with the concatenated response body', async function () {
    respond(200, ['PK', 'zip']);
    expect((await download(URL)).toString()).toEqual('PKzip');
  });
  it('rejects naming the URL and status on a non-200 response', async function () {
    respond(404, ['Not Found']);
    await expect(download(URL)).rejects.toThrow(`Failed to download ${URL}: HTTP 404`);
  });
  it('rejects when the request fails', async function () {
    const request = new EventEmitter();
    jest.spyOn(https, 'get').mockReturnValue(request);
    const result = download(URL);
    request.emit('error', new Error('ECONNRESET'));
    await expect(result).rejects.toThrow('ECONNRESET');
  });
});
