const path = require('node:path');
const fs = require('node:fs');
const webpack = require('webpack');

// Polyfill setImmediate for Jest environment (webpack requires it)
if (typeof setImmediate === 'undefined') {
  global.setImmediate = (fn, ...args) => setTimeout(fn, 0, ...args);
  global.clearImmediate = id => clearTimeout(id);
}

/* Helper to compile a webpack bundle and return the output */
function compileBundle(config) {
  return new Promise((resolve, reject) => {
    const compiler = webpack(config);
    compiler.run((err, stats) => {
      if (err) {
        reject(err);
        return;
      }
      if (stats.hasErrors()) {
        reject(new Error(stats.toString()));
        return;
      }
      resolve({ compiler, stats });
    });
  });
}

/* Helper to create test files for webpack compilation */
function createTestFiles(tempDir) {
  const entryFile = path.join(tempDir, 'entry.js');
  const cssFile = path.join(tempDir, 'styles.css');
  const asyncModuleFile = path.join(tempDir, 'asyncModule.js');

  fs.writeFileSync(cssFile, '.test { direction: ltr; margin-left: 10px; }');
  fs.writeFileSync(asyncModuleFile, `import './styles.css'; export default 'async';`);
  fs.writeFileSync(entryFile, `import('./asyncModule.js');`);

  return { entryFile, cssFile, asyncModuleFile };
}

module.exports = { compileBundle, createTestFiles };
