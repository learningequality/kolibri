<template>

  <div
    v-if="itemId || itemData"
    class="bibliotron-exercise perseus-root"
    :class="{ 'perseus-mobile': isMobile }"
    :dir="contentDirection"
    role="presentation"
    @keydown.enter.prevent="answerGiven"
    @keydown.capture="handleMathFieldKey"
    @keyup.capture="handleMathFieldKey"
  >
    <div
      class="framework-perseus"
      :style="{ margin: isMobile ? '0' : '0 24px' }"
    >
      <div
        ref="perseus"
        class="perseus"
      >
        <div class="loader-container">
          <KLinearLoader
            :delay="false"
            type="indeterminate"
          />
        </div>
      </div>
    </div>
    <NumericKeypad
      :lang="lang"
      :divideLabel="divideLabel"
      :buttonSets="keypadButtonSets"
      :keyLabels="keypadKeyLabels"
    />
  </div>

</template>


<script>

  // Import Wonder Blocks design tokens (CSS custom properties) required by
  // Perseus and math-input components.
  import '@khanacademy/wonder-blocks-tokens/styles.css';
  // Import Perseus and math-input CSS globally (not in scoped <style> block,
  // since Perseus renders via React and scoped selectors won't match).
  import '@khanacademy/perseus/styles.css';
  import '@khanacademy/math-input/styles.css';

  import invert from 'lodash/invert';
  import get from 'lodash/get';
  import isEqual from 'lodash/isEqual';
  import mapValues from 'lodash/mapValues';
  import ZipFile from 'kolibri-zip';
  import logger from 'kolibri-logging';
  import { Mapper, defaultFilePathMappers } from 'kolibri-zip/src/fileUtils';
  import { computed } from 'vue';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import useContentViewer from 'kolibri/composables/useContentViewer';
  import urls from 'kolibri/urls';
  import { createElement as e } from 'react';
  import { flushSync } from 'react-dom';
  import { createRoot } from 'react-dom/client';
  import * as perseus from '@khanacademy/perseus';
  import { getDivideSymbol, isFailure } from '@khanacademy/perseus-core';
  import { emptyWidgetsFunctional, isWidgetScoreable } from '@khanacademy/perseus-score';
  import { MathInputI18nContextProvider } from '@khanacademy/math-input';
  import { KeypadContext } from '@khanacademy/keypad-context';
  import { RenderStateRoot } from '@khanacademy/wonder-blocks-core';
  import useKeypad from 'kolibri-common/composables/useKeypad';
  import NumericKeypad from 'kolibri-common/components/NumericKeypad';
  import widgetSolver from '../widgetSolver';
  import expressionButtonSets from '../expressionButtonSets';
  import { migrateItem } from '../itemMigration';
  import { wrapMathInputMessages, wrapPerseusMessages } from '../translationUtils';
  import { localizeNumericResponses, readUserInput } from '../numericResponses';
  import { scoreItem } from '../scoring';
  import markLeftToRightRuns from '../leftToRightRuns';
  import perseusTranslator from '../translator';
  import imageMissing from './image_missing.svg';
  import TeX from './Tex';

  const translator = wrapPerseusMessages(perseusTranslator, {
    definitionIdentifier: ({ word }) => word,
  });
  const mathInputStrings = wrapMathInputMessages(translator);

  const logging = logger.getLogger(__filename);

  // perseus-score 10.0.1 registers no scorer for these, so isWidgetScoreable rejects them.
  const GRADED_CONTAINER_TYPES = ['graded-group', 'graded-group-set'];

  // Perseus 95's interactive graph (which also draws single-type graphers) and plotter draw
  // userInput only when they mount. Perseus mounts a static widget with options.correct.
  const MOUNT_INPUT_TYPES = ['grapher', 'interactive-graph', 'plotter'];

  function withRendererMountInput(renderer, input) {
    const widgets = withMountInput(renderer.widgets, input === undefined ? input : input || {});
    return widgets === renderer.widgets ? renderer : { ...renderer, widgets };
  }

  function withWidgetMountInput(widget, input) {
    if (widget.type === 'group' || widget.type === 'graded-group') {
      const options = withRendererMountInput(widget.options, input);
      return options === widget.options ? widget : { ...widget, options };
    }
    if (widget.type === 'graded-group-set') {
      const { gradedGroups } = widget.options;
      if (!Array.isArray(gradedGroups)) {
        return widget;
      }
      const mapped = gradedGroups.map(group => group && withRendererMountInput(group, input));
      return mapped.some((group, i) => group !== gradedGroups[i])
        ? { ...widget, options: { ...widget.options, gradedGroups: mapped } }
        : widget;
    }
    if (!MOUNT_INPUT_TYPES.includes(widget.type)) {
      return widget;
    }
    if (input === undefined) {
      return { ...widget, static: true };
    }
    if (input != null) {
      return { ...widget, static: true, options: { ...widget.options, correct: input } };
    }
    return widget;
  }

  /**
   * Makes the MOUNT_INPUT_TYPES widgets static, mounting with the given input.
   * @param {object} widgets - Perseus widgets map.
   * @param {object} [userInput] - Input to mount each widget with; omitted, its options.correct.
   * @returns {object} The widgets map; the same object when no widget changed.
   */
  function withMountInput(widgets, userInput) {
    const mapped = mapValues(widgets, (widget, id) =>
      withWidgetMountInput(widget, userInput ? (userInput[id] ?? null) : undefined),
    );
    return Object.keys(widgets).some(id => mapped[id] !== widgets[id]) ? mapped : widgets;
  }

  function withQuestionWidgets(item, widgets) {
    return { ...item, question: { ...item.question, widgets } };
  }

  // No-op stubs for Perseus dependency injection. Perseus requires these
  // but Kolibri doesn't use KA's analytics, video, or URL generation.
  const noOpAnalyticsEvent = async () => {};
  const perseusNoOpDependencies = {
    analytics: { onAnalyticsEvent: noOpAnalyticsEvent },
    generateUrl: ({ url }) => url,
    useVideo: () => ({ status: 'success', data: { video: null } }),
  };

  // Regex for all images, we use the differential matches in the first matching
  // group to determine if it's a graphie image or a regular image.
  const allImageRegex = /((web\+graphie:)?)\$\{☣ LOCALPATH\}\/([^)^"]+)/g;

  const svgLabelsRegex = /^web\+graphie:/;

  const blobImageRegex = /blob:[^)^"]+/g;

  /**
   * Global register of all Perseus files. This object is used to keep track of all Perseus files
   * across multiple instances of the PerseusRenderer. This allows for reuse of the same file and
   * prevents collisions between different instances where they might try to render the same image
   * from the same file, but with different URLs. This also allows us to only monkey patch the Util
   * functions once, as it gives us a global register and prevents duelling components from
   * overriding each other.
   * @type {{
   *  [key: string]: {
   *    zipFile: ZipFile,
   *    usageCounter: number,
   *    imageUrls: {[key: string]: string},
   *  },
   * }}
   * @property {ZipFile} zipFile - A ZipFile object for the Perseus file.
   * @property {number} usageCounter - The number of components using this object.
   * @property {{[key: string]: string}} imageUrls - A lookup object mapping from the image
   * filename to the URL generated for that image for display.
   */
  const globalPerseusFileRegistry = {};

  function retainPerseusFile(key) {
    if (globalPerseusFileRegistry[key]) {
      globalPerseusFileRegistry[key].usageCounter += 1;
      return false;
    }
    globalPerseusFileRegistry[key] = {
      zipFile: null,
      usageCounter: 1,
      imageUrls: {},
    };
    return true;
  }

  function setUpPerseusFile(defaultFile) {
    const perseusFileUrl = defaultFile.storage_url;
    if (retainPerseusFile(perseusFileUrl)) {
      class JSONMapper extends Mapper {
        getPaths() {
          return getImagePaths(this.file.toString());
        }
        replacePaths(packageFiles) {
          return replaceImageUrls(this.file.toString(), perseusFileUrl, packageFiles);
        }
      }

      const filePathMappers = {
        ...defaultFilePathMappers,
        json: JSONMapper,
      };
      globalPerseusFileRegistry[perseusFileUrl].zipFile = new ZipFile(perseusFileUrl, {
        filePathMappers,
        largeFileUrlGenerator: filepath => urls.zipContentUrl(defaultFile, filepath),
      });
    }
  }

  function cleanUpPerseusFile(perseusFileUrl) {
    if (globalPerseusFileRegistry[perseusFileUrl]) {
      globalPerseusFileRegistry[perseusFileUrl].usageCounter -= 1;
      if (globalPerseusFileRegistry[perseusFileUrl].usageCounter === 0) {
        const { zipFile } = globalPerseusFileRegistry[perseusFileUrl];
        if (zipFile) {
          zipFile.close();
        }
        delete globalPerseusFileRegistry[perseusFileUrl];
      }
    }
  }

  function basename(path) {
    return path.slice(path.lastIndexOf('/') + 1);
  }

  // Perseus looks images up by the name the item JSON references them by, which
  // in a QTI package differs from the packaged file path by its directory prefix.
  function lookupImageUrl(imageUrls, key) {
    if (imageUrls[key]) {
      return imageUrls[key];
    }
    const keyBase = basename(key);
    for (const mapKey in imageUrls) {
      if (basename(mapKey) === keyBase) {
        return imageUrls[mapKey];
      }
    }
    return;
  }

  function getImageUrl(key, zipFileUrl = null) {
    if (zipFileUrl !== null && globalPerseusFileRegistry[zipFileUrl]) {
      return lookupImageUrl(globalPerseusFileRegistry[zipFileUrl].imageUrls, key);
    }
    for (const file in globalPerseusFileRegistry) {
      const url = lookupImageUrl(globalPerseusFileRegistry[file].imageUrls, key);
      if (url) {
        return url;
      }
    }
    return;
  }

  function getImagePaths(itemResponse) {
    const graphieMatches = {};
    const imageMatches = {};
    const matches = Array.from(itemResponse.matchAll(allImageRegex));

    for (let i = 0; i < matches.length; i++) {
      const match = matches[i];
      if (match[1]) {
        // We have a match for the optional web+graphie matching group
        graphieMatches[match[3]] = true;
      } else {
        imageMatches[match[3]] = true;
      }
    }
    const graphieImages = Object.keys(graphieMatches);
    const images = Object.keys(imageMatches);
    const svgAndJson = graphieImages.reduce(
      (acc, image) => [...acc, `${image}.svg`, `${image}-data.json`],
      [],
    );
    return images.concat(svgAndJson);
  }

  function replaceImageUrls(itemResponse, zipFileUrl, packageFiles = {}) {
    const imageUrls = globalPerseusFileRegistry[zipFileUrl].imageUrls;
    Object.assign(imageUrls, packageFiles);
    // If the file is not present in the zip file, then fill in a missing image
    // file for images, and an empty dummy json file for json
    return itemResponse.replace(allImageRegex, (match, g1, g2, image) => {
      if (g1) {
        // Replace any placeholder values for image URLs with the
        // `web+graphie:` prefix separately from any others,
        // as they are parsed slightly differently to standard image
        // urls (Perseus adds the protocol in place of `web+graphie:`).
        if (!getImageUrl(image, zipFileUrl)) {
          imageUrls[image] = 'data:application/json,';
        }
        return `web+graphie:${image}`;
      } else {
        // Replace any placeholder values for image URLs with
        // the base URL for the perseus file we are reading from
        return getImageUrl(image, zipFileUrl) || imageMissing;
      }
    });
  }

  function restoreImageUrls(itemResponse, perseusFileUrl) {
    const imageUrls = globalPerseusFileRegistry[perseusFileUrl].imageUrls;
    const lookup = invert(imageUrls);
    return JSON.parse(
      JSON.stringify(itemResponse).replace(blobImageRegex, match => {
        // Make sure to add our prefix back in
        return '${☣ LOCALPATH}/' + lookup[match] || '';
      }),
    );
  }

  perseus.Util.getDataUrl = url => {
    return getImageUrl(url.replace(svgLabelsRegex, '') + '-data.json');
  };
  perseus.Util.getSvgUrl = url => {
    return getImageUrl(url.replace(svgLabelsRegex, '') + '.svg');
  };
  perseus.Util.getRealImageUrl = url => {
    if (perseus.Util.isLabeledSVG(url)) {
      return perseus.Util.getSvgUrl(url);
    }

    return url;
  };

  perseus.Util.getImageSizeModern = async function getImageSizeModern(url) {
    const image = new Image();

    return new Promise((resolve, reject) => {
      // Handle the success case
      image.onload = () => {
        resolve([image.naturalWidth, image.naturalHeight]);
      };

      // Handle the error case
      image.onerror = reject;

      // Kick off the loading
      image.src = perseus.Util.getRealImageUrl(url);
    });
  };

  // Cheap 32-bit string hash for deriving a stable React key from item data
  // when no itemId is available (items can be driven by the raw itemData prop).
  // It only needs to differ between distinct items; a collision merely falls
  // back to the previous in-place reconcile behaviour for that rare pair.
  function quickHash(str) {
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
      hash = (Math.imul(31, hash) + str.charCodeAt(i)) | 0;
    }
    return hash;
  }

  perseus.Util.getImageSize = (url, callback) => {
    // The previous implementation was only for IE11 compatibility,
    // which we do not support anymore.
    perseus.Util.getImageSizeModern(url).then(([width, height]) => {
      if (callback) {
        // Perseus calls this with a (width, height) callback and uses the two
        // arguments directly (e.g. SvgImage.onImageLoad sets imageDimensions:
        // [width, height]). getImageSizeModern resolves a [width, height] array,
        // so spread it — passing the array as a single arg makes width the whole
        // array and height undefined, yielding a NaN graphie box that falls back
        // to 340x340 and overflows/misaligns labels on auto-sized SVG images.
        callback(width, height);
      }
    });
  };

  export default {
    name: 'PerseusRendererIndex',
    components: {
      NumericKeypad,
    },
    setup(props, context) {
      const { windowBreakpoint } = useKResponsiveWindow();
      const {
        defaultFile,
        contentDirection,
        contentIsRtl,
        itemData,
        itemId,
        answerState,
        showCorrectAnswer,
        interactive,
        lang,
        registerAssessmentApi,
      } = useContentViewer(context);

      const { keypadAPI, keypadContextValue, handleKeyboardEvent } = useKeypad();
      // Our keypad sends DIVIDE to math-input's field, which writes `:` in Perseus's
      // `localesThatUseColon`.
      const divideLabel = computed(() => (getDivideSymbol(lang.value?.id) === ':' ? ':' : '÷'));
      const locale = computed(() => lang.value?.id || 'en');

      const keypadKeyLabels = {
        SIN: { label: mathInputStrings.sin, ariaLabel: perseusTranslator.sine$() },
        COS: { label: mathInputStrings.cos, ariaLabel: perseusTranslator.cosine$() },
        TAN: { label: mathInputStrings.tan, ariaLabel: perseusTranslator.tangent$() },
        LN: { label: 'ln', ariaLabel: perseusTranslator.naturalLog$() },
        LOG: { label: 'log', ariaLabel: perseusTranslator.logBase10$() },
        LT: { label: '<', ariaLabel: perseusTranslator.lessThanSign$() },
        GT: { label: '>', ariaLabel: perseusTranslator.greaterThanSign$() },
        NEQ: { label: '≠', ariaLabel: perseusTranslator.notEqualsSign$() },
        LEQ: { label: '≤', ariaLabel: perseusTranslator.lessThanOrEqualSign$() },
        GEQ: { label: '≥', ariaLabel: perseusTranslator.greaterThanOrEqualToSign$() },
        THETA: { label: 'θ', ariaLabel: perseusTranslator.theta$() },
      };

      function handleMathFieldKey(event) {
        if (!event.target.closest('.keypad-input')) {
          return;
        }
        // MathInput also presses physical keys on keyup, even when its item is read-only.
        // Stopping the event before React's root listener keeps it from pressing the key.
        const handled = interactive.value
          ? handleKeyboardEvent(event, lang.value?.id)
          : event.type === 'keyup';
        if (handled) {
          event.stopPropagation();
        }
      }

      return {
        divideLabel,
        windowBreakpoint,
        defaultFile,
        contentDirection,
        contentIsRtl,
        keypadAPI,
        keypadContextValue,
        keypadKeyLabels,
        handleMathFieldKey,
        itemData,
        itemId,
        answerState,
        showCorrectAnswer,
        interactive,
        lang,
        locale,
        registerAssessmentApi,
      };
    },
    data: () => ({
      // Is the perseus item loading?
      loading: true,
      itemRendererUpdating: false,
      // state about the answer
      message: null,
      // default item data
      item: {},
      // Store a copy of the blank state of a question to clear set answers later
      blankState: null,
      hintsVisible: 0,
    }),
    computed: {
      isMobile() {
        return this.windowBreakpoint < 3;
      },
      /* eslint-disable vue/no-unused-properties */
      availableHints() {
        /* eslint-enable */
        return this.totalHints - this.hintsVisible;
      },
      totalHints() {
        return get(this.item, 'hints.length', 0);
      },
      renderedItem() {
        if (!this.showCorrectAnswer || !this.item.question) {
          return this.item;
        }
        const widgets = withMountInput(this.item.question.widgets);
        return widgets === this.item.question.widgets
          ? this.item
          : withQuestionWidgets(this.item, widgets);
      },
      answerPresentation() {
        return [this.answerState, this.showCorrectAnswer];
      },
      keypadButtonSets() {
        return expressionButtonSets(get(this.item, 'question.widgets'));
      },
    },
    watch: {
      itemId() {
        this.loadItemData();
      },
      itemData(newItemData) {
        this.resolveItemData(newItemData);
      },
      answerPresentation([state, showSolution], [previousState, previousShowSolution]) {
        if (showSolution !== previousShowSolution) {
          if (state !== previousState) {
            this.hintsVisible = this.attemptHintCount(state);
          }
          if (this.itemRenderer && !this.loading) {
            this.$once('itemRendererUpdated', this.setAnswerAfterRender);
            this.renderItem();
          }
        } else if (state !== previousState) {
          this.resetState(state);
        }
      },
    },
    beforeDestroy() {
      this.tornDown = true;
      this.$emit('stopTracking');
      if (this._overflowResizeHandler) {
        window.removeEventListener('resize', this._overflowResizeHandler);
      }
      if (this.$refs.perseus) {
        this.$refs.perseus.removeEventListener('pointerdown', this.reshowKeypadOnInput);
      }
      this.clearItemRenderer();
      cleanUpPerseusFile(this.perseusFileUrl);
    },
    created() {
      // Expose the public assessment API (checkAnswer + progressive-reveal
      // hints) to consumers via the ContentViewer wrapper. The hint counts are
      // registered as computeds so they stay reactive to this component's state.
      this.registerAssessmentApi({
        checkAnswer: this.checkAnswer,
        takeHint: this.takeHint,
        availableHints: computed(() => this.availableHints),
        totalHints: computed(() => this.totalHints),
      });
      this.itemRenderer = null;
      this.root = null;
      // React key for the current item; set per new item in renderNewItem.
      this.itemRenderKey = null;
      this.mountCount = 0;
      this.problemNum = 0;
      // This is a local object for tracking image URLs
      // we use this to clean up image URLs just for this component
      this.imageUrls = {};
      // This is how Perseus handles dependency injection now
      // all of the following appear to be required, otherwise
      // Perseus will throw runtime errors.
      perseus.Dependencies.setDependencies({
        // JIPT stands for Just In Place Translation
        // i.e. the system used by Crowdin for in-context translation.
        JIPT: {
          useJIPT: false,
        },
        // This is the component that actually renders TeX either with KaTeX or Mathjax.
        TeX,
        isDevServer: process.env.NODE_ENV !== 'production',
        // We set this to 'en' regardless of the language being used, so as to
        // avoid Perseus trying to load localized data URLs. This allows our monkey patching
        // to be done more simply, and avoid having to do specific edits of the source code.
        kaLocale: 'en',
        // For some reason this is defined here as well as in the apiOptions
        isMobile: this.isMobile,
        // Identity function: we already preprocess all content URLs ourselves.
        // Despite generateUrl being added in v70, staticUrl is still read from
        // dependencies in v75 by the Protractor and Grapher widgets (for their
        // own bundled assets), so it must stay defined or those widgets throw.
        staticUrl: url => url,
        // Perseus 95's Iframe widget reads InitialRequestUrl.origin on every render.
        InitialRequestUrl: window.location,
        // Pass our logging object to capture Log messages from Perseus
        Log: logging,
      });
      perseus.init();
      // Try to load the appropriate directional CSS for the particular content
      this.$options.contentModule.loadDirectionalCSS(this.contentDirection).then(() => {
        if (this.tornDown) {
          return;
        }
        if (this.defaultFile) {
          this.loadItemData();
        } else if (this.itemData) {
          this.resolveItemData(this.itemData);
        }
        this.$emit('startTracking');
      });
    },
    methods: {
      validateItemData(obj) {
        return (
          [
            // A somewhat protracted validator to ensure that our item data conforms
            // to that expected by the Perseus ItemRenderer,
            // c.f. https://github.com/Khan/perseus/blob/master/src/item-renderer.jsx#L35
            'calculator',
            'chi2Table',
            'periodicTable',
            'tTable',
            'zTable',
          ].reduce(
            /* eslint-disable no-mixed-operators */
            // Loop through all of the above properties and ensure that if the 'answerArea'
            // property of the item has them, then their values are set to Booleans.
            (prev, key) =>
              !(
                !prev ||
                (Object.prototype.hasOwnProperty.call(obj.answerArea, key) &&
                  typeof obj.answerArea[key] !== 'boolean')
              ),
            true,
          ) &&
          // Check that the 'hints' property is an Array.
          Array.isArray(obj.hints) &&
          obj.hints.reduce(
            // Check that each hint in the hints array is an object (and not null)
            (prev, item) => item && typeof item === 'object',
            true,
          ) &&
          // Check that the question property is an object (and not null)
          obj.question &&
          typeof obj.question === 'object'
        );
        /* eslint-enable no-mixed-operators */
      },
      renderItem(item = this.renderedItem) {
        const renderKey = `${this.itemRenderKey}:${this.showCorrectAnswer}:${this.mountCount}`;
        if (this._renderKey !== renderKey) {
          this.keypadAPI.dismiss();
          this.keypadAPI.setKeyHandler(null);
          this._renderKey = renderKey;
        }
        this.itemRendererUpdating = true;
        // Data formatted in the form expected by the Server Item Renderer
        const itemRenderData = {
          hintsVisible: this.hintsVisible,
          item,
          problemNum: this.problemNum,
          reviewMode: this.showCorrectAnswer,
          showSolutions: this.showCorrectAnswer ? 'all' : 'none',
          apiOptions: {
            isArticle: false,
            // Pass in callbacks for widget interaction and focus change.
            // Here we dismiss answer error message on interaction and focus change.
            interactionCallback: this.interactionCallback,
            trackInteraction: this.interactionCallback,
            onFocusChange: this.dismissMessage,
            onInputError: logging.error,
            isMobile: this.isMobile,
            // Always use our custom keypad implementation
            customKeypad: true,
            readOnly: !this.interactive,
            hintProgressColor: this.$themeTokens.primary,
          },
          ref: itemRenderer => {
            this.itemRenderer = itemRenderer;
            if (itemRenderer) {
              // React ignores flushSync during a commit, and this ref callback runs in one.
              queueMicrotask(() => {
                this.itemRendererUpdating = false;
                this.$emit('itemRendererUpdated');
              });
            }
          },
          dependencies: perseusNoOpDependencies,
        };
        // Create react component with current item data.
        // If the component already existed, this will perform an update.
        const itemRendererElement = e(perseus.ServerItemRenderer, {
          // Keyed per loaded item so React remounts the item subtree (running
          // graphie cleanup) on item switch instead of reconciling imperative
          // graphie widget state in place, which crashes mid-swap. Stable
          // across hint re-renders (same key) so those still update in place.
          key: renderKey,
          ...itemRenderData,
          keypadElement: this.interactive ? this.keypadAPI : null,
        });
        const perseusStringsElement = e(perseus.PerseusI18nContextProvider, {
          locale: this.locale,
          strings: translator,
          children: itemRendererElement,
        });
        const mathInputStringsElement = e(MathInputI18nContextProvider, {
          locale: this.locale,
          strings: mathInputStrings,
          children: perseusStringsElement,
        });
        const dependencyContextElement = e(perseus.Dependencies.DependenciesContext.Provider, {
          value: perseusNoOpDependencies,
          children: mathInputStringsElement,
        });
        const keypadContextElement = e(KeypadContext.Provider, {
          value: this.keypadContextValue,
          children: dependencyContextElement,
        });
        const renderStateRootElement = e(RenderStateRoot, { children: keypadContextElement });
        if (!this.root) {
          this.root = createRoot(this.$refs.perseus);
          this.$refs.perseus.addEventListener('pointerdown', this.reshowKeypadOnInput);
        }
        this.root.render(renderStateRootElement);
      },
      remountItem(item) {
        this.mountCount += 1;
        this.renderItem(item);
      },
      renderNewItem() {
        // Clear any pending state reset calls
        this.$off('itemRendererUpdated');
        this.$once('itemRendererUpdated', () => {
          // Blur any previously focused element once we have rendered a new item
          this.itemRenderer.blur();
          // Wait for the itemRenderer to be updated before setting the answer
          // This is necessary because the itemRenderer may not be available immediately
          // or may be in the process of updating, and contain stale state from the previous item.
          // The first thing we do in setAnswer is read the blank state from the itemRenderer,
          // so we need to ensure that the itemRenderer is available and up to date first.
          this.setAnswerAfterRender();
        });
        // Derive a fresh key for this item so the item subtree remounts cleanly
        // rather than reconciling the previous item's graphie state. Prefer the
        // itemId; fall back to a hash of the item when driven by the itemData prop.
        this.itemRenderKey = this.itemId || quickHash(JSON.stringify(this.item));
        this.problemNum = Math.floor(Math.random() * 1000);
        this.hintsVisible = this.attemptHintCount(this.answerState);
        this.renderItem();
      },
      attemptHintCount(state) {
        if (!this.interactive) {
          return this.hintsVisible;
        }
        return state ? (state.hintsVisible ?? this.hintsVisible) : 0;
      },
      _resetState(val, clear = !val, count = this.hintsVisible) {
        if (count > this.hintsVisible) {
          const previous = this.getAnswerState();
          this.hintsVisible = count;
          this.$once('itemRendererUpdated', () => {
            const renderer = this.itemRenderer;
            this.$nextTick(() => {
              if (renderer === this.itemRenderer && val === this.answerState) {
                this.restoreAnswerState(previous);
                this._resetState(val);
              }
            });
          });
          this.remountItem();
          return;
        }
        if (count < this.hintsVisible) {
          this.hintsVisible = count;
          this.renderItem();
        }
        if (!this.blankState && this.renderedItem === this.item) {
          this.blankState = this.getAnswerState();
        }
        if (clear) {
          this.restoreAnswerState(this.blankState);
        }
        this.setAnswer();
        this.notifyProgrammaticInteraction();
      },
      resetState(val) {
        const count = this.attemptHintCount(val);
        // Because resetState is called in response to watching props, we need to ensure
        // that the itemRenderer is available and not in the process of updating before
        // we try to reset the state.
        if (this.itemRenderer && !this.itemRendererUpdating && !this.loading) {
          this._resetState(val, !val, count);
        } else {
          this.$once('itemRendererUpdated', () => {
            const renderer = this.itemRenderer;
            this.$nextTick(() => {
              if (renderer === this.itemRenderer && val === this.answerState) {
                this._resetState(val, !val, count);
              }
            });
          });
        }
      },
      clearItemRenderer() {
        // Clean up any existing itemRenderer to avoid leak memory
        // https://facebook.github.io/react/blog/2015/10/01/react-render-and-top-level-api.html
        // Nest this in a try catch block so that we can call this method aggressively
        // to ensure clean up without worrying about whether React has already cleaned up this
        // component.
        try {
          if (this.root) {
            this.root.unmount();
            this.root = null;
          }
          this.itemRenderer = null;
        } catch (e) {
          logging.debug('Error during unmounting of item renderer', e);
        }
      },
      getAnswerState() {
        if (!this.itemRenderer) {
          return {};
        }
        // Normalize non-Western numerals in typed answers so their saved state is ASCII;
        // other widgets save unchanged.
        const userInput = readUserInput(
          this.itemRenderer.getUserInput(),
          this.item.question.widgets,
          this.lang?.id,
        );
        // To prevent propagation of our locally replaced blob URLs into answers,
        // we need to replace them with the original URLs.
        return restoreImageUrls(
          { userInput, hintsVisible: this.hintsVisible },
          this.perseusFileUrl,
        );
      },
      restoreAnswerState(answerState) {
        if (!answerState) {
          return;
        }
        let userInput;
        if (answerState.userInput) {
          // New UserInputMap format
          userInput = answerState.userInput;
        } else if (answerState.question) {
          // Old serialized state format (pre-v75) — convert using deprecated helper.
          // This backward compatibility path must be kept indefinitely because
          // existing saved answer states in the wild use this format.
          userInput = perseus.deriveUserInputFromSerializedState(
            answerState.question,
            this.item.question.widgets,
          );
        }
        if (userInput) {
          // Restore image URLs from placeholders to blob URLs
          userInput = JSON.parse(replaceImageUrls(JSON.stringify(userInput), this.perseusFileUrl));
          userInput = localizeNumericResponses(
            userInput,
            this.item.question.widgets,
            this.lang?.id,
          );
          this.restoreUserInput(userInput);
        }
      },
      restoreUserInput(userInput) {
        const widgets = this.item.question.widgets;
        const mountWidgets = this.showCorrectAnswer ? widgets : withMountInput(widgets, userInput);
        if (
          mountWidgets === widgets ||
          isEqual(mountWidgets, withMountInput(widgets, this.itemRenderer.getUserInput()))
        ) {
          this.setUserInput(userInput);
          return;
        }
        flushSync(() => this.remountItem(withQuestionWidgets(this.item, mountWidgets)));
        flushSync(() => this.renderItem());
        this.setUserInput(userInput);
      },
      setUserInput(userInput) {
        for (const id of this.itemRenderer.getWidgetIds()) {
          if (userInput[id] !== undefined) {
            // Perseus's UserInputManager spreads the input of its last render into each
            // update, so unflushed updates overwrite one another.
            flushSync(() =>
              this.itemRenderer.questionRenderer.props.handleUserInput(id, userInput[id], false),
            );
          }
        }
      },
      setAnswerAfterRender() {
        const renderer = this.itemRenderer;
        this.$nextTick(() => {
          if (renderer !== this.itemRenderer) return;
          if (renderer.props.reviewMode !== this.showCorrectAnswer) {
            this.$once('itemRendererUpdated', this.setAnswerAfterRender);
            this.renderItem();
            return;
          }
          this._resetState(this.answerState, false);
        });
      },
      setAnswer() {
        // If a passed in answerState has user input or old-format question/hints, restore.
        if (this.answerState && (this.answerState.userInput || this.answerState.question)) {
          this.restoreAnswerState(this.answerState);
        } else if (this.showCorrectAnswer) {
          this.setCorrectAnswer();
        }
      },
      /**
       * Score the current answer state through the Perseus item renderer and
       * return the result, or null when the renderer is not yet ready.
       * @returns {?{correct: boolean, answerState: object, simpleAnswer: string}}
       * The check result, or null when no answer can be checked.
       * @public
       */
      checkAnswer() {
        if (this.itemRenderer && !this.loading) {
          // getAnswerState normalizes non-Western numerals in typed answers and
          // restores image URLs.
          const answerState = this.getAnswerState();
          const userInput = answerState.userInput;
          const widgetIds = this.itemRenderer.getWidgetIds();
          // Restore the rubric's image URLs too: getAnswerState put userInput into
          // ${☣ LOCALPATH} space, and image-content answers (orderer, sorter, …)
          // only score correct when rubric and userInput share one URL space.
          const rubric = restoreImageUrls(this.item.question, this.perseusFileUrl);
          const score = scoreItem(rubric, userInput, this.locale);
          const emptyWidgets = emptyWidgetsFunctional(
            rubric.widgets,
            widgetIds,
            userInput,
            this.locale,
          );
          const empty = emptyWidgets.length > 0;
          const correct = score.type === 'points' && score.earned === score.total;
          const message = score.message || null;

          if (message && empty) {
            this.message = message;
          }
          // Even if the answer is 'empty' according to perseus, it can contain
          // meaningful state - so we should still return it.
          // The most salient example of this is multi-select multiple choice
          // where if insufficient responses have been given, this is counted
          // as 'empty'.
          // We cannot reliably get simplified answers from Perseus, so don't try.
          const simpleAnswer = '';
          return {
            correct,
            answerState,
            simpleAnswer,
          };
        }
        return null;
      },
      answerGiven() {
        const answer = this.checkAnswer();
        if (answer) {
          this.$emit('answerGiven', answer);
        }
      },
      /**
       * Reveal the next hint and emit the updated answer state.
       * @public
       */
      takeHint() {
        if (this.itemRenderer && this.hintsVisible < this.totalHints) {
          this.hintsVisible += 1;
          this.renderItem();
          this.$emit('hintTaken', { answerState: this.getAnswerState() });
        }
      },
      notifyProgrammaticInteraction() {
        if (this.itemData?.emitProgrammaticInteractions) {
          this.$emit('interaction');
        }
      },
      interactionCallback() {
        this.$emit('interaction');
        this.dismissMessage();
      },
      dismissMessage() {
        // dismiss the error message when user click anywhere inside the perseus element.
        this.message = null;
      },
      reshowKeypadOnInput(event) {
        // MathInput's own click-to-reshow lags a render on mouse; do it on pointerdown.
        if (this.interactive && event.target.closest('.keypad-input')) {
          this.keypadAPI.activate();
        }
      },
      loadItemData() {
        // Only try to do this if itemId is defined.
        if (this.itemId && this.defaultFile && this.defaultFile.storage_url) {
          this.loading = true;
          if (this.perseusFileUrl !== this.defaultFile.storage_url) {
            cleanUpPerseusFile(this.perseusFileUrl);
            setUpPerseusFile(this.defaultFile);
            this.perseusFileUrl = this.defaultFile.storage_url;
          }
          globalPerseusFileRegistry[this.perseusFileUrl].zipFile
            .file(`${this.itemId}.json`)
            .then(itemFile => {
              const itemResponse = itemFile.toString();
              this.setItemData(JSON.parse(itemResponse));
              this.loading = false;
            })
            .catch(reason => {
              logging.debug('There was an error loading the assessment item data: ', reason);
              this.clearItemRenderer();
              this.$emit('itemError', reason);
            });
        }
      },
      resolveItemData(itemData) {
        if (itemData && itemData.perseusItemString) {
          const { perseusItemString, packageFiles, sourceId } = itemData;
          cleanUpPerseusFile(this.perseusFileUrl);
          retainPerseusFile(sourceId);
          this.perseusFileUrl = sourceId;
          const substituted = replaceImageUrls(perseusItemString, sourceId, packageFiles);
          this.setItemData(JSON.parse(substituted));
          this.loading = false;
        } else {
          this.setItemData(itemData);
        }
      },
      setItemData(itemData) {
        const result = migrateItem(itemData);
        if (isFailure(result)) {
          logging.warn('Failed to migrate Perseus item data', result.detail);
        }
        itemData = result.value;
        if (this.validateItemData(itemData)) {
          this.item = this.contentIsRtl ? markLeftToRightRuns(itemData) : itemData;
          // Don't store blank state for another item.
          this.blankState = null;

          // Clear any currently displayed hints when we render an item.
          this.hintsVisible = 0;

          // Clear any currently displayed messages when we render an item.
          this.dismissMessage();
          if (this.$el) {
            // Don't try to render if our component is not mounted yet.
            this.renderNewItem();
          } else {
            this.$once('mounted', this.renderNewItem);
          }
        } else {
          logging.warn('Loaded item was malformed', itemData);
        }
      },
      setCorrectAnswer() {
        const questionRenderer = this.itemRenderer.questionRenderer;
        const widgetProps = questionRenderer.state.widgetInfo;

        const solvableWidgetIds = questionRenderer.widgetIds.filter(
          id =>
            (isWidgetScoreable(widgetProps[id]) ||
              GRADED_CONTAINER_TYPES.includes(widgetProps[id]?.type)) &&
            perseus.Widgets.getWidget(widgetProps[id].type),
        );

        try {
          const currentInput = this.itemRenderer.getUserInput();
          const userInput = Object.fromEntries(
            solvableWidgetIds.map(id => {
              const solved = widgetSolver(widgetProps[id].type, widgetProps[id].options);
              return [
                id,
                widgetProps[id].type === 'group' ? { ...currentInput[id], ...solved } : solved,
              ];
            }),
          );
          this.setUserInput(
            localizeNumericResponses(userInput, this.item.question.widgets, this.lang?.id),
          );
        } catch (e) {
          logging.warn('Failed to show the correct answer', e);
          this.$emit('answerUnavailable');
          return;
        }
        for (const id of solvableWidgetIds) {
          try {
            questionRenderer.getWidgetInstance(id)?.blurInputPath?.('');
          } catch (e) {
            // Perseus's table widget throws on blurring an empty path.
            logging.debug('Failed to blur widget after showing the correct answer', e);
          }
        }
      },
    },
  };

</script>


<style lang="scss" scoped>

  /deep/ .perseus-hint-renderer {
    padding-left: 16px;
    border-left-style: none;
  }

  /deep/ .perseus-hint-label {
    margin-left: 16px;
  }

  .loader-container {
    width: 100%;
    height: 4px;
  }

  .perseus-mobile {
    .perseus {
      padding: 16px;
    }
  }

  .framework-perseus {
    position: relative; /* Make it a positioning context */
    display: flex;
    flex-direction: column;
    min-height: 100%; /* Take up all available vertical space */

    // Orderer widget wrapper. Stops it from going off screen right
    /deep/ .orderer {
      min-width: 0;
    }
  }

  .perseus {
    display: grid;
    flex: 1;
    // Use min(400px, 100%) to ensure that columns are at most 400px wide,
    // but can shrink to fit smaller screens
    grid-template-columns: repeat(auto-fit, minmax(#{'min(400px, 100%)'}, 1fr));
    gap: 10px; /* Optional: space between the grid items */
    align-content: start;
    padding: 24px;
    overflow: visible;
    background: white;
  }

  /deep/ .perseus {
    /* Override Perseus' responsive SVG image display which forces full width */
    .deprecated-perseus-container > .svg-image {
      display: inline-block;
      vertical-align: middle;
    }
  }

</style>


<style lang="scss">

  .perseus-root {
    position: relative;
    height: 100%;
    text-align: start;

    // Perseus v75 uses Aphrodite (CSS-in-JS) for its own styling, but
    // still expects certain browser defaults to be neutralized.
    // Unlike v22, a full Eric Meyer reset is too aggressive here — it
    // fights with Perseus's inline-block layout for radio choices.
    // Instead, we surgically reset just the elements that Kolibri's
    // global styles interfere with.
    fieldset {
      padding: 0;
      margin: 0;
      border: 0;
    }

    ol,
    ul {
      padding: 0;
      margin: 0;
      list-style: none;
    }

    table {
      border-spacing: 0;
      border-collapse: collapse;
    }

    fieldset[class*='perseus_'] {
      // The choice indicator is position:fixed with no insets, so it sits at
      // its static (top-left) position. Flex-centering the <li> resolves that
      // static position to vertical-center — without pulling the indicator into
      // flow, so Perseus' constant content offset (which keeps choices aligned
      // when review mode widens correct indicators) is preserved. Scoped to
      // role="listitem" to avoid other widgets' styled <li>s.
      li[role='listitem'] {
        display: flex;
        align-items: center;
      }

      // Perseus wraps the choices in a div with an inline overflow-x: auto.
      // Because one axis is non-visible, the browser forces overflow-y to auto
      // as well, producing a nested vertical scrollbar around the choices. Let
      // them flow into the surrounding scroll context instead. (!important is
      // required to beat Perseus' inline overflow-x.)
      > div {
        overflow: visible !important;
      }
    }

    // Disable Perseus' click-to-zoom on images (added in v72.2.0). It overlays
    // a full-size "Zoom image" button on every non-decorative image, including
    // tiny ones where zooming is unhelpful, and adds unwanted whitespace around
    // some formulas. There is no apiOption to opt out, so we hide the overlay
    // button (always a direct child of .svg-image) — the image still renders,
    // it just isn't clickable to zoom.
    .svg-image > button {
      display: none;
    }

    // Mafs draws axis tick labels as SVG <text> with an ASCII hyphen, which
    // the RTL bidi algorithm moves after the digit ("9-").
    .MafsView {
      /* rtl:ignore */
      direction: ltr;
    }

    // math-input's KeypadInput field; its MathQuill styles set no `direction`.
    // Perseus 78.2.0 styles hint answer fields (`.perseus-math-input`) as
    // `direction: ltr`, but our RTL build flips that to `rtl` and makes
    // Perseus' rule more specific than this one, so this needs `!important`.
    .keypad-input,
    .perseus-math-input {
      /*! rtl:ignore */
      direction: ltr !important;
    }

    // Perseus 78.2.0 centres each label-image marker on its point by shifting it
    // 12px left of a zero-width button. In RTL the marker starts from the
    // button's right edge instead, so it lands off its point. The marker's
    // answer label is drawn inside the same button (react-popper 2.3.0 does not
    // move it elsewhere in the page), so it is set back to RTL.
    &[dir='rtl'] .perseus-label-image-widget-instructions + div [aria-expanded] {
      /*! rtl:ignore */
      direction: ltr;

      > [aria-label] ~ * {
        /*! rtl:ignore */
        direction: rtl;
      }
    }
  }

</style>
