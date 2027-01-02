import 'intersection-observer';
import { nextTick } from 'vue';
import { render, fireEvent } from '@testing-library/vue';
import RecyclableScroller from '../RecyclableScroller';

const PAGE_HEIGHT = 500;
const VIEWPORT_HEIGHT = 800;
const PAGES = 9;
const CONTENT_HEIGHT = PAGE_HEIGHT * PAGES;

function renderScroller(extraListeners = {}) {
  const onUpdate = jest.fn();
  const { container } = render(RecyclableScroller, {
    props: {
      items: Array.from({ length: PAGES }, (_, index) => ({ index, size: PAGE_HEIGHT })),
      keyField: 'index',
      emitUpdate: true,
    },
    listeners: { update: onUpdate, ...extraListeners },
  });
  const scroller = container.querySelector('.vue-recycle-scroller');
  Object.defineProperty(scroller, 'clientHeight', { value: VIEWPORT_HEIGHT, configurable: true });
  Object.defineProperty(scroller, 'scrollHeight', { value: CONTENT_HEIGHT, configurable: true });
  return { scroller, onUpdate };
}

async function scrollTo(scroller, top) {
  scroller.scrollTop = top;
  await fireEvent.scroll(scroller);
  jest.runOnlyPendingTimers();
}

describe('RecyclableScroller', () => {
  beforeEach(() => {
    jest.useFakeTimers();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('does not emit update for a scroll shorter than an item before the end', async () => {
    const { scroller, onUpdate } = renderScroller();
    await scrollTo(scroller, 3000);
    onUpdate.mockClear();

    await scrollTo(scroller, 3100);

    expect(onUpdate).not.toHaveBeenCalled();
  });

  it('emits update when a scroll shorter than an item reaches the end', async () => {
    const { scroller, onUpdate } = renderScroller();
    await scrollTo(scroller, 3500);
    onUpdate.mockClear();

    await scrollTo(scroller, CONTENT_HEIGHT - VIEWPORT_HEIGHT);

    expect(onUpdate).toHaveBeenCalled();
  });

  describe('resize handling', () => {
    const OriginalResizeObserver = window.ResizeObserver;

    afterEach(() => {
      window.ResizeObserver = OriginalResizeObserver;
    });

    it('emits resize and updates visible items when the scroller element resizes', async () => {
      let notify;
      window.ResizeObserver = class {
        constructor(callback) {
          notify = callback;
          this.observe = jest.fn();
          this.disconnect = jest.fn();
        }
      };
      const onResize = jest.fn();
      const { scroller, onUpdate } = renderScroller({ resize: onResize });
      await nextTick();
      onUpdate.mockClear();

      Object.defineProperty(scroller, 'clientHeight', { value: 2500, configurable: true });
      notify([]);

      expect(onResize).toHaveBeenCalledTimes(1);
      expect(onUpdate).toHaveBeenCalled();
      const [startIndex, endIndex] = onUpdate.mock.calls[0];
      expect(startIndex).toBe(0);
      expect(endIndex).toBeGreaterThan(2);
    });

    it('emits resize and updates visible items when the window resizes without ResizeObserver', async () => {
      delete window.ResizeObserver;
      const onResize = jest.fn();
      const { scroller, onUpdate } = renderScroller({ resize: onResize });
      await nextTick();
      onUpdate.mockClear();

      Object.defineProperty(scroller, 'clientHeight', { value: 2500, configurable: true });
      await fireEvent(window, new Event('resize'));

      expect(onResize).toHaveBeenCalledTimes(1);
      expect(onUpdate).toHaveBeenCalled();
    });
  });
});
