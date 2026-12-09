import { nextTick, ref } from 'vue';
import { render, screen } from '@testing-library/vue';
import useElementResize from '../useElementResize';

// jsdom has no ResizeObserver, so stand one in that lets a test resize the
// elements it observes.
const observers = new Set();

class FakeResizeObserver {
  constructor(callback) {
    this.callback = callback;
    this.targets = new Set();
    observers.add(this);
  }
  observe(el) {
    this.targets.add(el);
  }
  unobserve(el) {
    this.targets.delete(el);
  }
  disconnect() {
    this.targets.clear();
    observers.delete(this);
  }
}

function resizeElement(el) {
  for (const observer of observers) {
    if (observer.targets.has(el)) {
      observer.callback([{ target: el }], observer);
    }
  }
}

function resizeWindow() {
  window.dispatchEvent(new Event('resize'));
}

async function renderHarness(callback) {
  const Harness = {
    template: '<div data-testid="target" ref="target"></div>',
    setup() {
      const target = ref(null);
      useElementResize(target, callback);
      return { target };
    },
  };
  const result = render(Harness);
  // The observer attaches once the template ref is populated after mount.
  await nextTick();
  return result;
}

describe('useElementResize', () => {
  describe('when ResizeObserver is defined', () => {
    beforeEach(() => {
      window.ResizeObserver = FakeResizeObserver;
    });

    afterEach(() => {
      delete window.ResizeObserver;
      observers.clear();
    });

    it('calls the callback when the target element resizes', async () => {
      const callback = jest.fn();
      await renderHarness(callback);

      resizeElement(screen.getByTestId('target'));

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it('calls the callback when the window resizes', async () => {
      const callback = jest.fn();
      await renderHarness(callback);

      resizeWindow();

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it('stops calling the callback once unmounted', async () => {
      const callback = jest.fn();
      const { unmount } = await renderHarness(callback);
      const target = screen.getByTestId('target');

      unmount();
      resizeElement(target);
      resizeWindow();

      expect(callback).not.toHaveBeenCalled();
    });
  });

  describe('when ResizeObserver is undefined', () => {
    it('still calls the callback when the window resizes', async () => {
      expect('ResizeObserver' in window).toBe(false);
      const callback = jest.fn();
      await renderHarness(callback);

      resizeWindow();

      expect(callback).toHaveBeenCalledTimes(1);
    });
  });
});
