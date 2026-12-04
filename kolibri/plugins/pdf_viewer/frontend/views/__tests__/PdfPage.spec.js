import { render } from '@testing-library/vue';
import * as mockPDFJS from '../__mocks__/pdfjsMock';
import PdfPage from '../PdfPage';
import { EventBus } from '../../utils/event_utils';

jest.mock('pdfjs-dist/legacy/build/pdf', () => mockPDFJS);

function makeWrapper(options = {}) {
  return render(PdfPage, {
    ...options,
    props: {
      pageNumber: 1,
      pdfPage: mockPDFJS.PdfPage,
      pageReady: false,
      scale: 1,
      firstPageHeight: 600,
      firstPageWidth: 800,
      ...(options.propsData || options.props),
      eventBus: new EventBus(),
    },
  });
}

describe('PdfPage', () => {
  let resolutionListeners;

  beforeAll(() => {
    HTMLCanvasElement.prototype.getContext = () => {};
    window.matchMedia = () => ({
      addListener: listener => resolutionListeners.add(listener),
      removeListener: listener => resolutionListeners.delete(listener),
    });
  });

  beforeEach(() => {
    jest.clearAllMocks();
    resolutionListeners = new Set();
  });

  afterAll(() => {
    HTMLCanvasElement.prototype.getContext = undefined;
    delete window.matchMedia;
  });

  it('smoke test', () => {
    const wrapper = makeWrapper();
    expect(wrapper.container).toBeTruthy();
  });

  describe('canvas pdf page', () => {
    it('Should render the page if the page is loaded', async () => {
      const pdfPage = mockPDFJS.PdfPage;
      makeWrapper({
        props: {
          pdfPage,
          pageReady: true,
        },
      });
      await global.flushPromises();
      expect(pdfPage.render).toHaveBeenCalled();
    });

    it('Should not render the page if the page is not loaded', async () => {
      const pdfPage = mockPDFJS.PdfPage;
      makeWrapper({
        props: {
          pdfPage,
          pageReady: false,
        },
      });
      await global.flushPromises();
      expect(pdfPage.render).not.toHaveBeenCalled();
    });

    it('Should render the page after the page is loaded', async () => {
      const pdfPage = mockPDFJS.PdfPage;
      const wrapper = makeWrapper({
        props: {
          pdfPage,
          pageReady: false,
        },
      });
      await global.flushPromises();
      await wrapper.updateProps({ pageReady: true });
      await global.flushPromises();
      expect(pdfPage.render).toHaveBeenCalled();
    });

    it('Should show the canvas just after page rendering is complete', async () => {
      const pdfPage = mockPDFJS.PdfPage;
      const wrapper = makeWrapper({
        props: {
          pdfPage,
          pageReady: false,
        },
      });
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveStyle({ display: 'none' });

      await wrapper.updateProps({ pageReady: true });
      await global.flushPromises();
      expect(canvas).not.toHaveStyle({ display: 'none' });
    });
  });

  describe('canvas resolution', () => {
    function makePage(width, height) {
      return {
        ...mockPDFJS.PdfPage,
        getViewport: jest.fn(() => ({ width, height })),
      };
    }

    function setDevicePixelRatio(value) {
      Object.defineProperty(window, 'devicePixelRatio', { value, configurable: true });
    }

    afterEach(() => {
      setDevicePixelRatio(1);
    });

    it('draws one canvas pixel per device pixel on a high density screen', async () => {
      setDevicePixelRatio(2);
      const pdfPage = makePage(400, 500);
      const wrapper = makeWrapper({ props: { pdfPage, pageReady: true } });
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveAttribute('width', '800');
      expect(canvas).toHaveAttribute('height', '1000');
      expect(canvas).toHaveStyle({ width: '400px', height: '500px' });
      expect(pdfPage.render).toHaveBeenCalledWith(
        expect.objectContaining({ transform: [2, 0, 0, 2, 0, 0] }),
      );
    });

    it('keeps canvas pixels equal to CSS pixels on a standard density screen', async () => {
      const pdfPage = makePage(400, 500);
      const wrapper = makeWrapper({ props: { pdfPage, pageReady: true } });
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveAttribute('width', '400');
      expect(canvas).toHaveAttribute('height', '500');
    });

    it('sizes the canvas element to whole canvas pixels for a fractional page size', async () => {
      const pdfPage = makePage(1080.8, 1398.68);
      const wrapper = makeWrapper({ props: { pdfPage, pageReady: true } });
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveAttribute('width', '1080');
      expect(canvas).toHaveAttribute('height', '1398');
      expect(canvas).toHaveStyle({ width: '1080px', height: '1398px' });
    });

    it('limits the canvas size for a zoomed page on a high density screen', async () => {
      setDevicePixelRatio(3);
      const pdfPage = makePage(2000, 2500);
      const wrapper = makeWrapper({ props: { pdfPage, pageReady: true } });
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveAttribute('width', '3663');
      expect(canvas).toHaveAttribute('height', '4579');
      expect(pdfPage.render.mock.calls[0][0].transform[0]).toBeCloseTo(1.8318);
    });

    it('draws fewer canvas pixels than CSS pixels for a page larger than the limit', async () => {
      const pdfPage = makePage(8192, 8192);
      const wrapper = makeWrapper({ props: { pdfPage, pageReady: true } });
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveAttribute('width', '4096');
      expect(canvas).toHaveAttribute('height', '4096');
      expect(canvas).toHaveStyle({ width: '8192px', height: '8192px' });
      expect(pdfPage.render).toHaveBeenCalledWith(
        expect.objectContaining({ transform: [0.5, 0, 0, 0.5, 0, 0] }),
      );
    });

    it('re-renders at the new resolution when the device pixel ratio changes', async () => {
      const pdfPage = makePage(400, 500);
      const wrapper = makeWrapper({ props: { pdfPage, pageReady: true } });
      await global.flushPromises();

      setDevicePixelRatio(2);
      [...resolutionListeners].forEach(listener => listener());
      await global.flushPromises();

      const canvas = wrapper.container.querySelector('canvas');
      expect(canvas).toHaveAttribute('width', '800');
      expect(canvas).toHaveAttribute('height', '1000');
      expect(pdfPage.render).toHaveBeenLastCalledWith(
        expect.objectContaining({ transform: [2, 0, 0, 2, 0, 0] }),
      );
    });

    it('stops listening for device pixel ratio changes when unmounted', async () => {
      const wrapper = makeWrapper({ props: { pdfPage: makePage(400, 500), pageReady: true } });
      await global.flushPromises();

      wrapper.unmount();
      expect(resolutionListeners.size).toBe(0);
    });
  });

  describe('Text layer', () => {
    it('Should render the text layer if the page is loaded', async () => {
      const pdfPage = mockPDFJS.PdfPage;
      makeWrapper({
        props: {
          pdfPage,
          pageReady: true,
        },
      });
      await global.flushPromises();
      expect(mockPDFJS.renderTextLayer).toHaveBeenCalled();
    });

    it('Should not render the text layer if the page is not loaded', async () => {
      const pdfPage = mockPDFJS.PdfPage;
      makeWrapper({
        props: {
          pdfPage,
          pageReady: false,
        },
      });
      await global.flushPromises();
      expect(mockPDFJS.renderTextLayer).not.toHaveBeenCalled();
    });
  });
});
