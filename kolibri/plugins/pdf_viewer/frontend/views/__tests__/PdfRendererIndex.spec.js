import { render, screen, fireEvent, createEvent } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
// eslint-disable-next-line import-x/named
import useContentViewer, { useContentViewerMock } from 'kolibri/composables/useContentViewer';
import PdfRendererIndex from '../PdfRendererIndex';
import * as mockPDFJS from '../__mocks__/pdfjsMock';

jest.mock('kolibri/composables/useContentViewer');

jest.mock('kolibri/urls');
jest.mock('pdfjs-dist/legacy/build/pdf', () => require('../__mocks__/pdfjsMock'));
jest.mock('lodash/debounce', () => fn => fn);
jest.mock('lodash/throttle', () => fn => fn);

const { zoomIn$, zoomOut$, bookmarksLabel$ } = coreStrings;

const DUMMY_PDF_URL = 'http://localhost:8000/test.pdf';

let vm = null;

function makeWrapper(options = {}) {
  return render(PdfRendererIndex, {
    ...options,
    data: () => ({
      defaultFile: { storage_url: DUMMY_PDF_URL },
      ...options.data,
    }),
    mixins: [
      {
        created() {
          if (typeof this.handleUpdate === 'function' && typeof this.zoomIn === 'function') {
            vm = this;
          }
        },
      },
    ],
  });
}

async function loadPdfContainer(options) {
  const wrapper = makeWrapper(options);
  mockPDFJS.loadingDocument.onProgress({ loaded: 10, total: 10 });
  await global.flushPromises();
  return wrapper;
}

describe('PdfRendererIndex', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    vm = null; // Explicitly reset module-level state to prevent test leakage
  });

  describe('updateProgress method', () => {
    let context = {};

    beforeEach(() => {
      context = {
        forceDurationBasedProgress: null,
        $emit: jest.fn(),
        durationBasedProgress: 0.1,
        savedVisitedPages: { 1: 'true', 2: 'true', 3: 'true' },
        totalPages: 9,
      };
    });

    it('should calculate progress using "pages visited/total" by default', () => {
      PdfRendererIndex.methods.updateProgress.call(context);

      expect(context.$emit).toHaveBeenCalledWith('updateProgress', 3 / 9);
      expect(context.$emit).not.toHaveBeenCalledWith(
        'updateProgress',
        context.durationBasedProgress,
      );
    });

    it('should use time-based tracking when forceDurationBasedProgress is true', () => {
      context.forceDurationBasedProgress = true;
      PdfRendererIndex.methods.updateProgress.call(context);

      expect(context.$emit).toHaveBeenCalledWith('updateProgress', 0.1);
    });
  });

  describe('First render', () => {
    it('smoke test', () => {
      const wrapper = makeWrapper();
      expect(wrapper.container).toBeTruthy();
    });

    it('should get the pdf Document', () => {
      makeWrapper({
        data: () => ({ defaultFile: { storage_url: DUMMY_PDF_URL } }),
      });
      expect(mockPDFJS.getDocument).toHaveBeenCalledWith(
        expect.objectContaining({ url: DUMMY_PDF_URL }),
      );
    });

    it('should get the pdf Document Outline', async () => {
      await loadPdfContainer();
      expect(mockPDFJS.PdfDocument.getOutline).toHaveBeenCalled();
    });

    describe('Document loading progress', () => {
      it('should show Loading component while pdf Document is loading', () => {
        const wrapper = makeWrapper();
        expect(wrapper.container.querySelector('.progress-bar')).toBeInTheDocument();

        mockPDFJS.loadingDocument.onProgress({ loaded: 1, total: 10 });
        expect(wrapper.container.querySelector('.pdf-container')).not.toBeInTheDocument();
      });

      it('should hide Loading component when pdf Document is loaded', async () => {
        const wrapper = await loadPdfContainer();
        expect(wrapper.container.querySelector('.progress-bar')).not.toBeInTheDocument();
        expect(wrapper.container.querySelector('.pdf-container')).toBeInTheDocument();
      });
    });

    describe('Pdf Pages loading', () => {
      it('should load first page if there is no saved Location', async () => {
        await loadPdfContainer();
        expect(mockPDFJS.PdfDocument.getPage).toHaveBeenCalledWith(1);
      });

      it('should load the proper page when there is a saved location', async () => {
        const savedLocation = 0.2;
        mockPDFJS.PdfDocument.numPages = 10;
        useContentViewer.mockImplementationOnce(() =>
          useContentViewerMock({
            extraFields: { contentState: { savedLocation, savedVisitedPages: {} } },
          }),
        );
        await loadPdfContainer();
        expect(mockPDFJS.PdfDocument.getPage).toHaveBeenCalledWith(3);
      });
    });
  });

  describe('Pdf Pages loading on user scroll', () => {
    it('should load required pages strictly within the index range bounds', async () => {
      await loadPdfContainer();

      mockPDFJS.PdfDocument.getPage.mockClear();

      const startIndex = 1;
      const endIndex = 3;

      // Note: RecycleList uses virtual scrolling which cannot be reliably simulated via
      // DOM events in JSDOM. Emitting the @update event directly from the ref ensures
      // we test the integration path without relying on fragile scroll simulation.
      vm.$refs.recycleList.$emit('update', startIndex, endIndex);
      await global.flushPromises();

      // Full VTL rendering(unlike shallowMount) naturally loads 3 visible pages
      // plus 4 buffer pages = 7 total pages.
      const EXPECTED_PAGE_LOADS = 7;
      expect(mockPDFJS.PdfDocument.getPage).toHaveBeenCalledTimes(EXPECTED_PAGE_LOADS);

      for (let i = startIndex; i <= endIndex; i++) {
        expect(mockPDFJS.PdfDocument.getPage).toHaveBeenCalledWith(i + 1);
      }
    });

    it('should cache loaded pages and not fetch them again', async () => {
      mockPDFJS.PdfDocument.numPages = 5;
      await loadPdfContainer();

      vm.$refs.recycleList.$emit('update', 2, 3);
      await global.flushPromises();

      const expectedLoadedPages = [true, false, true, true, false];

      vm.pdfPages.forEach((page, index) => {
        expect(page.resolved).toBe(expectedLoadedPages[index]);
        if (page.resolved) {
          expect(page.page).not.toBeNull();
        }
      });
    });

    it('should not load pages that are already loaded', async () => {
      await loadPdfContainer();

      vm.$refs.recycleList.$emit('update', 0, 0);
      await global.flushPromises();

      mockPDFJS.PdfDocument.getPage.mockClear();

      vm.$refs.recycleList.$emit('update', 0, 0);
      await global.flushPromises();

      expect(mockPDFJS.PdfDocument.getPage).not.toHaveBeenCalled();
    });
  });

  describe('Stored visited pages', () => {
    it('Should set the first page as visited on mount', async () => {
      await loadPdfContainer();

      vm.$refs.recycleList.$emit('update', 0, 0);
      await global.flushPromises();

      expect(vm.savedVisitedPages[1]).toBe(true);
    });

    it('Should set the proper page visited when user scrolls', async () => {
      mockPDFJS.PdfDocument.numPages = 10;
      await loadPdfContainer();

      // calculatePosition relies on actual DOM layout heights which JSDOM lacks.
      // We pragmatically override it here to verify the specific page-saving logic.
      vm.calculatePosition = () => 0.15;

      vm.$refs.recycleList.$emit('update', 1, 2);
      await global.flushPromises();

      expect(vm.savedVisitedPages[2]).toBe(true);
    });

    it('sets the last page visited when a fractional scroll reaches the end', async () => {
      mockPDFJS.PdfDocument.numPages = 10;
      await loadPdfContainer();
      const scroller = vm.$refs.recycleList.$el;
      Object.defineProperty(scroller, 'scrollHeight', { value: 5000 });
      Object.defineProperty(scroller, 'clientHeight', { value: 800 });
      Object.defineProperty(scroller, 'scrollTop', { get: () => 4199.5, set: () => {} });

      vm.$refs.recycleList.$emit('update', 8, 9);
      vm.$refs.recycleList.$emit('update', 8, 9);
      await global.flushPromises();

      expect(vm.savedVisitedPages[10]).toBe(true);
    });

    describe('with several pages on screen at the end', () => {
      async function scrollThrough(numPages, { scrollHeight, clientHeight, tops }) {
        mockPDFJS.PdfDocument.numPages = numPages;
        await loadPdfContainer();
        const scroller = vm.$refs.recycleList.$el;
        let top = 0;
        Object.defineProperty(scroller, 'scrollHeight', { value: scrollHeight });
        Object.defineProperty(scroller, 'clientHeight', { value: clientHeight });
        Object.defineProperty(scroller, 'scrollTop', { get: () => top, set: () => {} });
        vm.$refs.recycleList.$emit('update', 0, 0);
        for (const t of tops) {
          top = t;
          vm.$refs.recycleList.$emit('update', 0, 0);
        }
        await global.flushPromises();
        return Object.keys(vm.savedVisitedPages).map(Number);
      }

      beforeEach(() => {
        localStorage.removeItem('pdf_scale');
      });

      it('visits every page when scrolled step by step to the end', async () => {
        const tops = [0, 200, 400, 600, 800, 1000, 1200, 1288];
        const visited = await scrollThrough(9, { scrollHeight: 2088, clientHeight: 800, tops });

        expect(visited.sort((a, b) => a - b)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
      });

      it('visits every page when all pages fit on screen', async () => {
        const visited = await scrollThrough(3, {
          scrollHeight: 800,
          clientHeight: 800,
          tops: [0],
        });

        expect(visited.sort((a, b) => a - b)).toEqual([1, 2, 3]);
      });

      it('does not visit the pages skipped by a jump to the end', async () => {
        const visited = await scrollThrough(9, {
          scrollHeight: 2088,
          clientHeight: 800,
          tops: [1288],
        });

        expect(visited.sort((a, b) => a - b)).toEqual([1, 6, 7, 8, 9]);
      });
    });
  });

  describe('Pdf controls (Zoom Behavior)', () => {
    it('should show the pdf controls on mount', async () => {
      const wrapper = await loadPdfContainer();
      expect(wrapper.container.querySelector('.pdf-controls-container')).toBeInTheDocument();
    });

    it('increases the scale when the user clicks the zoom in button', async () => {
      await loadPdfContainer();

      // Override JSDOM's failed layout math (0/0 = NaN) with a valid starting number.
      // Asserting against vm.scale is a pragmatic compromise because JSDOM lacks a visual
      // layout engine to verify CSS transform scale changes directly on the DOM.
      vm.scale = 1;
      const initialScale = vm.scale;

      const zoomInBtn = screen.getByRole('button', { name: zoomIn$() });
      await fireEvent.click(zoomInBtn);
      await global.flushPromises();

      // Verifies behavioral effect: the click actually increased the scale value!
      expect(vm.scale).toBeGreaterThan(initialScale);
    });

    it('decreases the scale when the user clicks the zoom out button', async () => {
      await loadPdfContainer();

      vm.scale = 1;

      // Click zoom in first to ensure we have room to zoom back out
      const zoomInBtn = screen.getByRole('button', { name: zoomIn$() });
      await fireEvent.click(zoomInBtn);
      await global.flushPromises();

      const zoomedScale = vm.scale;

      const zoomOutBtn = screen.getByRole('button', { name: zoomOut$() });
      await fireEvent.click(zoomOutBtn);
      await global.flushPromises();

      // Verifies behavioral effect: the click actually decreased the scale value!
      expect(vm.scale).toBeLessThan(zoomedScale);
    });
  });

  describe('Touch gestures', () => {
    function touchAt(target, identifier, x, y) {
      return { identifier, target, clientX: x, clientY: y, pageX: x, pageY: y };
    }

    function dispatchTouch(makeEvent, target, touches, changedTouches = touches) {
      const event = makeEvent(target, { touches, targetTouches: touches, changedTouches });
      target.dispatchEvent(event);
      return event;
    }

    beforeEach(() => {
      localStorage.removeItem('pdf_scale');
    });

    it.each([
      ['vertical', [200, 400], [200, 100]],
      ['horizontal', [300, 300], [80, 300]],
    ])('leaves a one-finger %s drag to the browser', async (_, [x0, y0], [x1, y1]) => {
      const wrapper = await loadPdfContainer();
      const pages = wrapper.container.querySelector('.vue-recycle-scroller-item-wrapper');
      const finger = (x, y) => [touchAt(pages, 0, x, y)];

      dispatchTouch(createEvent.touchStart, pages, finger(x0, y0));
      const moves = [1, 2, 3, 4, 5, 6].map(step =>
        dispatchTouch(
          createEvent.touchMove,
          pages,
          finger(x0 + ((x1 - x0) * step) / 6, y0 + ((y1 - y0) * step) / 6),
        ),
      );
      dispatchTouch(createEvent.touchEnd, pages, [], finger(x1, y1));

      expect(moves.map(move => move.defaultPrevented)).not.toContain(true);
    });

    it('does not zoom the PDF on a two-finger spread', async () => {
      const wrapper = await loadPdfContainer();
      const scroller = wrapper.container.querySelector('.pdf-container');
      const fingers = gap => [
        touchAt(scroller, 0, 200 - gap, 300),
        touchAt(scroller, 1, 200 + gap, 300),
      ];

      dispatchTouch(createEvent.touchStart, scroller, fingers(20));
      for (let gap = 30; gap <= 120; gap += 15) {
        dispatchTouch(createEvent.touchMove, scroller, fingers(gap));
      }
      dispatchTouch(createEvent.touchEnd, scroller, [], fingers(120));
      await global.flushPromises();

      expect(localStorage.getItem('pdf_scale')).toBeNull();
    });
  });

  describe('Viewer resize', () => {
    afterEach(() => {
      localStorage.removeItem('pdf_scale');
    });

    it('re-fits the page scale when the viewer width changes', async () => {
      localStorage.removeItem('pdf_scale');
      await loadPdfContainer();
      const scroller = vm.$refs.recycleList.$el;
      vm.firstPageWidth = 100;
      Object.defineProperty(scroller, 'clientWidth', { value: 800, configurable: true });
      await fireEvent(window, new Event('resize'));
      await global.flushPromises();
      const initialScale = vm.scale;
      expect(initialScale).toBeGreaterThan(0);

      Object.defineProperty(scroller, 'clientWidth', { value: 400, configurable: true });
      await fireEvent(window, new Event('resize'));
      await global.flushPromises();

      expect(vm.scale).toBeCloseTo(initialScale / 2);
    });

    it('keeps a saved zoom when the viewer resizes', async () => {
      await loadPdfContainer();
      vm.firstPageWidth = 100;
      localStorage.setItem('pdf_scale', '2');
      vm.scale = 2;
      await global.flushPromises();

      vm.$refs.recycleList.$emit('resize');

      expect(vm.scale).toBe(2);
    });
  });

  describe('Sidebar toggle', () => {
    it('notifies the scroller of resize when toggling the bookmarks sidebar', async () => {
      mockPDFJS.PdfDocument.getOutline.mockResolvedValueOnce([
        { title: 'Chapter 1', dest: null, items: [] },
      ]);
      await loadPdfContainer();
      const onUpdate = jest.fn();
      vm.$refs.recycleList.$on('update', onUpdate);

      const bookmarksBtn = screen.getByRole('button', { name: bookmarksLabel$() });
      await fireEvent.click(bookmarksBtn);
      await global.flushPromises();

      expect(onUpdate).toHaveBeenCalled();
    });
  });
});
