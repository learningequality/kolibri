import { nextTick, ref } from 'vue';
import { render, screen } from '@testing-library/vue';
import useElementResize from '../useElementResize';

function mountHarness(callback) {
  const Harness = {
    template: '<div data-testid="target" ref="target"></div>',
    setup() {
      const target = ref(null);
      useElementResize(target, callback);
      return { target };
    },
  };
  return render(Harness);
}

describe('useElementResize', () => {
  let originalResizeObserver;

  beforeEach(() => {
    originalResizeObserver = global.ResizeObserver;
  });

  afterEach(() => {
    global.ResizeObserver = originalResizeObserver;
    jest.restoreAllMocks();
  });

  describe('when ResizeObserver is defined', () => {
    let observerCallback;
    let observeMock;
    let disconnectMock;

    beforeEach(() => {
      observeMock = jest.fn();
      disconnectMock = jest.fn();
      global.ResizeObserver = jest.fn(cb => {
        observerCallback = cb;
        return {
          observe: observeMock,
          disconnect: disconnectMock,
          unobserve: jest.fn(),
        };
      });
    });

    it('invokes callback when the target element resizes', async () => {
      const callback = jest.fn();
      mountHarness(callback);
      await nextTick();

      const target = screen.getByTestId('target');
      expect(observeMock).toHaveBeenCalledWith(target, expect.any(Object));

      const entries = [{ target, contentRect: { width: 200, height: 100 } }];
      observerCallback(entries);

      expect(callback).toHaveBeenCalledTimes(1);
      expect(callback).toHaveBeenCalledWith(entries);
    });

    it('invokes callback when the window resizes', () => {
      const callback = jest.fn();
      mountHarness(callback);

      window.dispatchEvent(new Event('resize'));

      expect(callback).toHaveBeenCalledTimes(1);
    });

    it('cleans up observers and listeners on unmount', () => {
      const callback = jest.fn();
      const { unmount } = mountHarness(callback);

      unmount();
      window.dispatchEvent(new Event('resize'));

      expect(disconnectMock).toHaveBeenCalled();
      expect(callback).not.toHaveBeenCalled();
    });
  });

  describe('when ResizeObserver is undefined', () => {
    beforeEach(() => {
      delete global.ResizeObserver;
    });

    it('does not throw and still invokes callback on window resize', () => {
      const callback = jest.fn();
      const { unmount } = mountHarness(callback);

      window.dispatchEvent(new Event('resize'));

      expect(callback).toHaveBeenCalledTimes(1);

      unmount();
      window.dispatchEvent(new Event('resize'));
      expect(callback).toHaveBeenCalledTimes(1);
    });
  });
});
