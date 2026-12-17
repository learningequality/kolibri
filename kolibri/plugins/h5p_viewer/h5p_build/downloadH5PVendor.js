const fs = require('node:fs');
const https = require('node:https');
const path = require('node:path');
const JSZip = require('jszip');
const { PurgeCSS } = require('purgecss');

const targetFolder = path.resolve(__dirname, './vendor/h5p');

const h5pStaticFolder = path.resolve(__dirname, '../static/h5p');

const logging = console; // eslint-disable-line no-console

const purger = new PurgeCSS();

const excludedScripts = {
  'js/jquery.js': 'Kolibri uses jQuery from npm',
  'js/request-queue.js': 'h5pBundle.js stubs H5P.OfflineRequestQueue',
  'js/h5p-action-bar.js':
    'H5P.ActionBar only runs when displayOptions.frame is truthy, and H5PRunner.js sets it to false',
};

const kolibriScripts = ['js/h5p-resizer.js'];

const assetFolders = ['fonts/', 'images/'];

function phpArray(classesPhp, name) {
  const match = classesPhp.match(new RegExp(`public static \\$${name} = array\\(([\\s\\S]*?)\\);`));
  const entries = match ? [...match[1].matchAll(/'([^']+)'/g)].map(m => m[1]) : [];
  if (!entries.length) {
    throw new Error(`H5PCore::$${name} not found in h5p.classes.php, or lists no files`);
  }
  return entries;
}

function coreFiles(classesPhp) {
  const styles = phpArray(classesPhp, 'styles');
  const scripts = phpArray(classesPhp, 'scripts');
  const stale = Object.keys(excludedScripts).filter(file => !scripts.includes(file));
  if (stale.length) {
    throw new Error(`Excluded files no longer in H5PCore::$scripts: ${stale.join(', ')}`);
  }
  return {
    styles,
    scripts: scripts.filter(file => !(file in excludedScripts)).concat(kolibriScripts),
  };
}

function coreModuleSource({ styles, scripts }) {
  return [
    ...styles.map(file => `import './${file}';`),
    ...scripts.map(file => `require('./${file}');`),
    '',
  ].join('\n');
}

function download(url) {
  return new Promise((resolve, reject) => {
    https
      .get(url, res => {
        if (res.statusCode !== 200) {
          res.resume();
          reject(new Error(`Failed to download ${url}: HTTP ${res.statusCode}`));
          return;
        }
        const data = [];

        // don't set the encoding, it will break everything !
        // or, if you must, set it to null. In that case the chunk will be a string.

        res.on('data', chunk => data.push(chunk));
        res.on('end', () => resolve(Buffer.concat(data)));
        res.on('error', reject);
      })
      .on('error', reject);
  });
}

async function purgeCss(css) {
  const [result] = await purger.purge({
    css: [{ raw: css }],
    safelist: [/^((?!hub).)*$/],
    blocklist: [/hub/],
  });
  return result.css;
}

async function writeFile(file, outputPath) {
  const content = outputPath.endsWith('css')
    ? await purgeCss(await file.async('string'))
    : await file.async('nodebuffer');
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  fs.writeFileSync(outputPath, content);
}

async function main() {
  const h5pCommit = fs.readFileSync(path.resolve(__dirname, './.h5p-commit-sha'), 'utf8').trim();
  const zipUrl = `https://codeload.github.com/h5p/h5p-php-library/zip/${h5pCommit}`;
  const zip = await JSZip.loadAsync(await download(zipUrl));
  const [classesFile] = zip.file(/^[^/]+\/h5p\.classes\.php$/);
  if (!classesFile) {
    throw new Error(`h5p.classes.php not found in ${zipUrl}`);
  }
  const root = path.posix.dirname(classesFile.name) + '/';
  const files = coreFiles(await classesFile.async('string'));
  const listed = [...files.styles, ...files.scripts];
  const listedFiles = listed.map(name => zip.file(root + name));
  const missing = listed.filter((name, i) => !listedFiles[i]);
  if (missing.length) {
    throw new Error(`Listed in H5PCore but not in ${zipUrl}: ${missing.join(', ')}`);
  }
  for (const [file, reason] of Object.entries(excludedScripts)) {
    logging.log(`Excluding ${file}: ${reason}`);
  }

  fs.rmSync(targetFolder, { recursive: true, force: true });
  fs.rmSync(h5pStaticFolder, { recursive: true, force: true });

  const assets = zip.filter(
    (name, file) => !file.dir && assetFolders.some(folder => name.startsWith(root + folder)),
  );
  const toWrite = [...listedFiles, ...assets];
  await Promise.all(
    toWrite.map(file => writeFile(file, path.join(targetFolder, file.name.slice(root.length)))),
  );
  fs.writeFileSync(path.join(targetFolder, 'core.js'), coreModuleSource(files));
  logging.log(`${toWrite.length} files downloaded and unpacked`);
}

if (require.main === module) {
  main();
}

module.exports = { coreFiles, coreModuleSource, download, purgeCss };
