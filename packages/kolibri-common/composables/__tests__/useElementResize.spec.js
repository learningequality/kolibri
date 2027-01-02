import { nextTick, ref } from 'vue';
import { render, fireEvent, screen } from '@testing-library/vue';
import useElementResize from '../useElementResize';

function renderHarness(callback) {
  return render({
    template: '<div ref="target" data-testid="target"></div>',
    setup() {
      const target = ref(null);
      useElementResize(target, callback);
      return { target };
    },
  });
}

describe('useElementResize', () => {
  const OriginalResizeObserver = window.ResizeObserver;

  afterEach(() => {
    window.ResizeObserver = OriginalResizeObserver;
  });

  describe('with ResizeObserver', () => {
    let notify;
    let observe;

    beforeEach(() => {
      observe = jest.fn();
      window.ResizeObserver = class {
        constructor(callback) {
          notify = callback;
          this.observe = observe;
          this.disconnect = jest.fn();
        }
      };
    });

    it('calls the callback when the target resizes', async () => {
      const callback = jest.fn();
      renderHarness(callback);
      await nextTick();
      expect(observe.mock.calls[0][0]).toBe(screen.getByTestId('target'));

      notify([]);

      expect(callback).toHaveBeenCalled();
    });

    it('calls the callback when the window resizes', async () => {
      const callback = jest.fn();
      renderHarness(callback);

      await fireEvent(window, new Event('resize'));

      expect(callback).toHaveBeenCalled();
    });
  });

  describe('without ResizeObserver', () => {
    beforeEach(() => {
      delete window.ResizeObserver;
    });

    it('mounts without error', async () => {
      const callback = jest.fn();

      expect(() => renderHarness(callback)).not.toThrow();
      await nextTick();
    });

    it('calls the callback when the window resizes', async () => {
      const callback = jest.fn();
      renderHarness(callback);

      await fireEvent(window, new Event('resize'));

      expect(callback).toHaveBeenCalled();
    });
  });
});
