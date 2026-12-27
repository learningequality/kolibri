import ZipFile from 'kolibri-zip';
import { DOMMapper, defaultFilePathMappers } from 'kolibri-zip/src/fileUtils';
import { zipcontentArchiveUrl, zipcontentEntryUrl } from 'kolibri-sandbox/zipcontent';
import playerManifest from '../../bloom_build/bloom_build.json';

const domParser = new DOMParser();

const domSerializer = new XMLSerializer();

// Attributes whose value Bloom Player looks up in the book's audio folder.
const audioFileAttributes = [
  'data-backgroundaudio',
  'data-sound',
  'data-correct-sound',
  'data-wrong-sound',
];

function getAudioReferences(dom) {
  const references = [];
  for (const element of dom.querySelectorAll('.audio-sentence')) {
    const fileName = element.getAttribute('data-audio-src') || `${element.id}.mp3`;
    references.push({ element, attribute: 'data-audio-src', path: `audio/${fileName}` });
  }
  for (const attribute of audioFileAttributes) {
    for (const element of dom.querySelectorAll(`[${attribute}]`)) {
      const fileName = element.getAttribute(attribute);
      if (fileName) {
        references.push({ element, attribute, path: `audio/${fileName}` });
      }
    }
  }
  return references;
}

function parse(fileContents, mimeType) {
  return domParser.parseFromString(fileContents.trim(), mimeType);
}

function serialize(dom, mimeType) {
  if (mimeType === 'text/html') {
    // Remove the namespace attribute from the root element
    // as serializeToString adds it by default and without this
    // it gets repeated.
    dom.documentElement.removeAttribute('xmlns');
  }
  return domSerializer.serializeToString(dom);
}

function replaceAudioFiles(dom, packageFiles) {
  for (const { element, attribute, path } of getAudioReferences(dom)) {
    if (packageFiles[path]) {
      element.setAttribute(attribute, packageFiles[path]);
    }
  }
}

function keepOriginalHrefs(dom, packageFiles) {
  const originalPaths = {};
  for (const [path, url] of Object.entries(packageFiles)) {
    originalPaths[url] = path;
  }
  for (const link of dom.querySelectorAll('link[href]')) {
    const originalPath = originalPaths[link.getAttribute('href')];
    if (originalPath) {
      link.setAttribute('data-original-href', originalPath);
    }
  }
}

class BloomDOMMapper extends DOMMapper {
  constructor(file, zipcontentUrl) {
    super(file);
    const dom = parse(file.toString(), file.mimeType);
    this.audioPaths = getAudioReferences(dom).map(({ path }) => path);
    this.iframeSources = [];
    if (zipcontentUrl) {
      this.zipcontentUrl = zipcontentUrl;
      this.archiveBase = new URL(
        zipcontentEntryUrl(`${window.location.protocol}//archive.invalid`, file.name),
      );
      this.iframeSources = Array.from(dom.querySelectorAll('iframe[src]'), iframe =>
        iframe.getAttribute('src'),
      );
    }
  }

  getPaths() {
    const paths = super.getPaths();
    for (const src of this.iframeSources) {
      // Normalised as kolibri-zip's getDOMPaths does (fileUtils.js queryParamRegex).
      const index = paths.indexOf(decodeURIComponent(src.replace(/([^?)]+)?(\?.*)/g, '$1')));
      if (index !== -1) {
        paths.splice(index, 1);
      }
    }
    return paths.concat(this.audioPaths);
  }

  replacePaths(packageFiles) {
    const dom = parse(super.replacePaths(packageFiles), this.file.mimeType);
    const iframes = dom.querySelectorAll('iframe[src]');
    this.iframeSources.forEach((src, index) => {
      iframes[index].setAttribute('src', this.resolveIframeSrc(src));
    });
    keepOriginalHrefs(dom, packageFiles);
    replaceAudioFiles(dom, packageFiles);
    return serialize(dom, this.file.mimeType);
  }

  resolveIframeSrc(src) {
    if (/^[\t\n\f\r ]*$/.test(src)) {
      return src;
    }
    try {
      const base = this.archiveBase;
      const target = new URL(src, base);
      const inheritsArchiveOrigin =
        target.origin === base.origin &&
        new URL(src, `${base.protocol}//relative.invalid/`).origin !== base.origin;
      return inheritsArchiveOrigin
        ? this.zipcontentUrl + target.href.slice(base.origin.length)
        : target.href;
    } catch {
      return src;
    }
  }
}

/*
 * Class that manages loading, parsing, and running an Bloom file.
 * Loads the entire Bloom file to the frontend, and then unzips, parses,
 * and turns each file into a Blob and generates a URL for that blob.
 * (this is the same mechanism that EpubJS uses to render Epubs in the frontend).
 * We mirror the path substitution done in the PHP implementation for
 * CSS concatenation, to ensure that all relatively referenced assets
 * in CSS files are instead referenced by their new Blob URLs.
 */
export default class BloomRunner {
  async init(iframe, filepath) {
    // For each Bloom package, an object that maps the original file
    // reference in the Bloom file to a blob URL reference
    this.packageFiles = {};
    // The iframe that we should be loading Bloom in - this is probably not the
    // same as the current window context that the Bloom constructor has been
    // invoked in.
    this.iframe = iframe;
    // This is the path to the Bloompub file which we load in its entirety.
    this.filepath = filepath;
    // A fallback URL to the zipcontent endpoint for this Bloom file
    this.zipcontentUrl = zipcontentArchiveUrl(this.filepath);
    const zipcontentUrl = this.zipcontentUrl;
    class BookDOMMapper extends BloomDOMMapper {
      constructor(file) {
        super(file, file.name === bookName ? zipcontentUrl : undefined);
      }
    }
    // Override the default file path mappers to include our custom BookDOMMapper
    // which handles the special audio file references and the book's iframes.
    const filePathMappers = {
      ...defaultFilePathMappers,
      htm: BookDOMMapper,
      html: BookDOMMapper,
      xml: BookDOMMapper,
      xhtml: BookDOMMapper,
    };
    const largeFileUrlGenerator = filePath => zipcontentEntryUrl(this.zipcontentUrl, filePath);
    this.zip = new ZipFile(this.filepath, { filePathMappers, largeFileUrlGenerator });
    const names = await this.zip.getFileNames();
    const bookName = names.includes('index.htm')
      ? 'index.htm'
      : names.find(name => name.endsWith('.htm'));
    if (!bookName) {
      throw new Error('No .htm book found in the Bloom archive');
    }
    await this.processFiles(bookName);
    this.initBloom();
  }

  /*
   * Start Bloom player in the contentWindow.
   */
  initBloom() {
    const params = {
      url: this.contentUrl,
      metaJsonUrl: this.metaUrl,
      independent: false,
      hideFullScreenButton: true,
      initiallyShowAppBar: true,
      allowToggleAppBar: false,
    };
    if (this.distributionUrl) {
      params.distributionUrl = this.distributionUrl;
    }
    if (this.questionsUrl) {
      params.questionsJsonUrl = this.questionsUrl;
    }
    const options = new URLSearchParams(params);

    this.iframe.src = `../bloom/${playerManifest.filename}?${options.toString()}`;
  }

  /*
   * Get the htm file, distribution file, and meta.json file from the zip.
   */
  processFiles(bookName) {
    return Promise.all([
      this.zip.file(bookName).then(book => {
        this.contentUrl = book.toUrl();
      }),
      this.zip.file('.distribution').then(distributionFile => {
        this.distributionUrl = distributionFile?.toUrl();
      }),
      this.zip.file('meta.json').then(meta => {
        this.metaUrl = meta.toUrl();
      }),
      this.zip.file('questions.json').then(questions => {
        this.questionsUrl = questions?.toUrl();
      }),
    ]);
  }
}
