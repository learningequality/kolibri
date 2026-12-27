const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { gunzipSync } = require('node:zlib');
const compressFile = require('../compress');

const CONTENT = 'body { color: red; }';

describe('compressFile', () => {
  let directory;
  let file;

  beforeEach(() => {
    directory = fs.mkdtempSync(path.join(os.tmpdir(), 'kolibri-compress-'));
    file = path.join(directory, 'app.css');
    fs.writeFileSync(file, CONTENT);
  });

  afterEach(() => {
    fs.rmSync(directory, { recursive: true, force: true });
  });

  it('should keep the contents of a file it has already compressed', async () => {
    await compressFile(file);
    await compressFile(file);

    expect(gunzipSync(fs.readFileSync(`${file}.gz`)).toString()).toEqual(CONTENT);
    expect(fs.readFileSync(`${file}.file_size`, 'utf-8')).toEqual(String(CONTENT.length));
  });

  it('should compress a file rebuilt since it was last compressed', async () => {
    const rebuilt = 'body { color: blue; }';
    await compressFile(file);
    fs.writeFileSync(file, rebuilt);
    await compressFile(file);

    expect(gunzipSync(fs.readFileSync(`${file}.gz`)).toString()).toEqual(rebuilt);
    expect(fs.readFileSync(`${file}.file_size`, 'utf-8')).toEqual(String(rebuilt.length));
  });
});
