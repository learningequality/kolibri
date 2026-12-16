import { ref } from 'vue';
import { fireEvent, render, screen, waitFor } from '@testing-library/vue';
import useReturnFocusOnUnmount from '../useReturnFocusOnUnmount';

const PAGE_TITLE = 'Page title';
const OPENER = 'Open';
const OTHER = 'Other';
const CLOSE = 'Close';

const Dialog = {
  props: { withContainer: { type: Boolean, default: false } },
  setup(props) {
    const container = ref(null);
    useReturnFocusOnUnmount(props.withContainer ? container : undefined);
    return { container };
  },
  template: `<div ref="container"><button @click="$emit('close')">${CLOSE}</button></div>`,
};

function renderPage({ withContainer = false, keepOpener = true } = {}) {
  return render(
    {
      components: { Dialog },
      data: () => ({ open: false, withContainer, keepOpener }),
      template: `
      <main>
        <h1>${PAGE_TITLE}</h1>
        <button v-if="keepOpener || !open" @click="open = true">${OPENER}</button>
        <button>${OTHER}</button>
        <transition name="fade">
          <Dialog v-if="open" :withContainer="withContainer" @close="open = false" />
        </transition>
      </main>
    `,
    },
    // @testing-library/vue stubs <transition>, so a closed dialog would leave the DOM at once.
    // eslint-disable-next-line kolibri/tests-no-stubs
    { stubs: { transition: false } },
  );
}

async function openThenClose({ focusOpener = true, focusInside = false } = {}) {
  const opener = screen.getByRole('button', { name: OPENER });
  if (focusOpener) {
    opener.focus();
  }
  await fireEvent.click(opener);
  const close = screen.getByRole('button', { name: CLOSE });
  if (focusInside) {
    close.focus();
  }
  await fireEvent.click(close);
}

describe('useReturnFocusOnUnmount', () => {
  it('returns focus to the opener when focus dropped to <body>', async () => {
    renderPage();
    await openThenClose();
    document.activeElement.blur();

    await waitFor(() => expect(screen.getByRole('button', { name: OPENER })).toHaveFocus());
  });

  it('leaves focus that moved elsewhere', async () => {
    renderPage();
    await openThenClose();
    const other = screen.getByRole('button', { name: OTHER });
    other.focus();

    await new Promise(resolve => setTimeout(resolve));
    expect(other).toHaveFocus();
  });

  it('returns focus left inside the container to the opener', async () => {
    renderPage({ withContainer: true });
    await openThenClose({ focusInside: true });

    await waitFor(() => expect(screen.getByRole('button', { name: OPENER })).toHaveFocus());
  });

  it('focuses the page h1 when the opener is gone', async () => {
    renderPage({ withContainer: true, keepOpener: false });
    await openThenClose({ focusInside: true });

    const heading = screen.getByRole('heading', { level: 1, name: PAGE_TITLE });
    await waitFor(() => expect(heading).toHaveFocus());
  });

  it('focuses the page h1 when it opened with nothing focused but held focus', async () => {
    renderPage({ withContainer: true });
    await openThenClose({ focusOpener: false, focusInside: true });

    const heading = screen.getByRole('heading', { level: 1, name: PAGE_TITLE });
    await waitFor(() => expect(heading).toHaveFocus());
  });

  it('leaves focus alone when it opened and closed with nothing focused', async () => {
    renderPage({ withContainer: true });
    await openThenClose({ focusOpener: false });

    await new Promise(resolve => setTimeout(resolve));
    expect(document.body).toHaveFocus();
  });
});
