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
    let disconnect;

    beforeEach(() => {
      observe = jest.fn();
      disconnect = jest.fn();
      window.ResizeObserver = class {
        constructor(callback) {
          notify = callback;
          this.observe = observe;
          this.disconnect = disconnect;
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

    it('cleans up observers and listeners on unmount', async () => {
      const callback = jest.fn();
      const { unmount } = renderHarness(callback);
      await nextTick();

      unmount();
      await fireEvent(window, new Event('resize'));

      expect(disconnect).toHaveBeenCalled();
      expect(callback).not.toHaveBeenCalled();
    });

    it('handles a null target ref without observing or throwing', async () => {
      const callback = jest.fn();
      expect(() =>
        render({
          template: '<div></div>',
          setup() {
            const target = ref(null);
            useElementResize(target, callback);
          },
        }),
      ).not.toThrow();
      await nextTick();

      expect(observe).not.toHaveBeenCalled();
      await fireEvent(window, new Event('resize'));
      expect(callback).toHaveBeenCalledTimes(1);
    });

    it('observes the target when the ref changes from null to an element after mount', async () => {
      const callback = jest.fn();
      const target = ref(null);
      render({
        template: '<div data-testid="late"></div>',
        setup() {
          useElementResize(target, callback);
        },
      });
      await nextTick();
      expect(observe).not.toHaveBeenCalled();

      target.value = screen.getByTestId('late');
      await nextTick();
      expect(observe.mock.calls[0][0]).toBe(screen.getByTestId('late'));

      notify([]);
      expect(callback).toHaveBeenCalledTimes(1);
    });
  });

  describe('without ResizeObserver', () => {
    beforeEach(() => {
      delete window.ResizeObserver;
    });

    it('mounts without observing the target', async () => {
      const callback = jest.fn();

      expect(() => renderHarness(callback)).not.toThrow();
      await nextTick();
      expect(callback).not.toHaveBeenCalled();
    });

    it('calls the callback when the window resizes', async () => {
      const callback = jest.fn();
      renderHarness(callback);

      await fireEvent(window, new Event('resize'));

      expect(callback).toHaveBeenCalled();
    });

    it('removes the window resize listener on unmount', async () => {
      const callback = jest.fn();
      const { unmount } = renderHarness(callback);
      await nextTick();

      unmount();
      await fireEvent(window, new Event('resize'));

      expect(callback).not.toHaveBeenCalled();
    });
  });
});
