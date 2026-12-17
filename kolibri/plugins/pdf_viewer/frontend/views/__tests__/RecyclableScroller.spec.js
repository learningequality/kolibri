import 'intersection-observer';
import { render, fireEvent } from '@testing-library/vue';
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
