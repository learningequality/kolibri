// Simple webpack loader that rewrites the KA CDN protractor image URL in
// Perseus JS to a locally bundled copy of the SVG, so the protractor in the
// interactive graph widget works offline. Perseus declares the URL as a plain
// string constant, so we swap the literal for an import of our local file
// and let webpack's asset handling emit it and produce the runtime URL.
// Perseus 95 ships only ES modules, where webpack leaves require() unresolved.
const path = require('node:path');

const CDN_URL = 'https://cdn.kastatic.org/images/perseus/protractor.svg';

const protractorPath = JSON.stringify(path.join(__dirname, 'frontend', 'protractor.svg'));
const protractorUrl = '__kolibriPerseusProtractorUrl';

module.exports = function (source) {
  return `import ${protractorUrl} from ${protractorPath};\n${source.replace(
    JSON.stringify(CDN_URL),
    protractorUrl,
  )}`;
};

module.exports.CDN_URL = CDN_URL;
