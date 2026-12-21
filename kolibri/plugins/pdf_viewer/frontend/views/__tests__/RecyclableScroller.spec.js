import 'intersection-observer';
import { nextTick } from 'vue';
import { render, fireEvent, screen } from '@testing-library/vue';
import RecyclableScroller from '../RecyclableScroller';

const PAGE_HEIGHT = 500;
const VIEWPORT_HEIGHT = 800;
const PAGES = 9;
const CONTENT_HEIGHT = PAGE_HEIGHT * PAGES;

function renderScroller() {
  const onUpdate = jest.fn();
  const { container } = render(RecyclableScroller, {
    props: {
      items: Array.from({ length: PAGES }, (_, index) => ({ index, size: PAGE_HEIGHT })),
      keyField: 'index',
      emitUpdate: true,
    },
    listeners: { update: onUpdate },
  });
  const scroller = container.querySelector('.vue-recycle-scroller');
  Object.defineProperty(scroller, 'clientHeight', { value: VIEWPORT_HEIGHT });
  Object.defineProperty(scroller, 'scrollHeight', { value: CONTENT_HEIGHT });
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
});

describe('RecyclableScroller resizing', () => {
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

  beforeEach(() => {
    window.ResizeObserver = FakeResizeObserver;
  });

  afterEach(() => {
    delete window.ResizeObserver;
    observers.clear();
  });

  async function renderSizedScroller() {
    let height = VIEWPORT_HEIGHT;
    const { container } = render(RecyclableScroller, {
      props: {
        items: Array.from({ length: PAGES }, (_, index) => ({ index, size: PAGE_HEIGHT })),
        keyField: 'index',
        buffer: 0,
      },
      scopedSlots: {
        default: '<div :data-testid="`page-${props.item.index}`"></div>',
      },
    });
    const scroller = container.querySelector('.vue-recycle-scroller');
    Object.defineProperty(scroller, 'clientHeight', { get: () => height });
    Object.defineProperty(scroller, 'scrollHeight', { value: CONTENT_HEIGHT });
    // Wait for the scroller to become ready and lay out its first pages.
    await nextTick();
    await nextTick();
    return {
      scroller,
      setHeight(value) {
        height = value;
      },
    };
  }

  it('renders the pages a taller viewport reveals, without scrolling', async () => {
    const { scroller, setHeight } = await renderSizedScroller();
    expect(screen.getByTestId('page-1')).toBeInTheDocument();
    expect(screen.queryByTestId('page-3')).not.toBeInTheDocument();

    setHeight(PAGE_HEIGHT * 4);
    resizeElement(scroller);
    await nextTick();

    expect(screen.getByTestId('page-3')).toBeInTheDocument();
  });

  it('renders the pages a taller viewport reveals on a window resize', async () => {
    const { setHeight } = await renderSizedScroller();
    expect(screen.queryByTestId('page-3')).not.toBeInTheDocument();

    setHeight(PAGE_HEIGHT * 4);
    window.dispatchEvent(new Event('resize'));
    await nextTick();

    expect(screen.getByTestId('page-3')).toBeInTheDocument();
  });
});
