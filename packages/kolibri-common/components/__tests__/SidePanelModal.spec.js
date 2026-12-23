import { nextTick, ref } from 'vue';
import { render, screen } from '@testing-library/vue';
import SidePanelModal from '../SidePanelModal';

const HEADING = 'Page heading';
const OPENER = 'Open panel';
const PANEL_BUTTON = 'Save';
const FIRST_TITLE = 'First title';
const SECOND_TITLE = 'Second title';
const LABEL = 'Panel label';

const panelOpen = ref(false);
const openerShown = ref(true);

const Page = {
  name: 'Page',
  setup: () => ({ panelOpen, openerShown }),
  render(h) {
    return h('div', { attrs: { id: 'main' } }, [
      h('h1', HEADING),
      this.openerShown ? h('button', OPENER) : null,
      this.panelOpen
        ? h(SidePanelModal, { props: { alignment: 'right' } }, [h('button', PANEL_BUTTON)])
        : null,
    ]);
  },
};

const TitledPanel = {
  props: {
    ariaLabel: { type: String, default: null },
    headingId: { type: String, default: null },
    showSecond: { type: Boolean, default: false },
  },
  render(h) {
    return h(SidePanelModal, {
      props: { alignment: 'right', ariaLabel: this.ariaLabel },
      scopedSlots: {
        header: () =>
          this.showSecond
            ? h('h1', { key: 'second' }, SECOND_TITLE)
            : h('h1', { key: 'first', attrs: { id: this.headingId } }, FIRST_TITLE),
      },
    });
  },
};

async function flushTimers() {
  await nextTick();
  await new Promise(resolve => setTimeout(resolve));
}

async function openPanelFromOpener() {
  render(Page);
  screen.getByRole('button', { name: OPENER }).focus();
  panelOpen.value = true;
  await flushTimers();
  screen.getByRole('button', { name: PANEL_BUTTON }).focus();
}

describe('SidePanelModal focus on close', () => {
  beforeEach(() => {
    panelOpen.value = false;
    openerShown.value = true;
  });

  it('returns focus to its opener', async () => {
    await openPanelFromOpener();
    panelOpen.value = false;
    await flushTimers();
    expect(screen.getByRole('button', { name: OPENER })).toHaveFocus();
  });

  it('focuses the page heading when its opener is gone', async () => {
    await openPanelFromOpener();
    openerShown.value = false;
    panelOpen.value = false;
    await flushTimers();
    expect(screen.getByRole('heading', { name: HEADING })).toHaveFocus();
  });

  it('leaves focus alone when nothing was focused at open', async () => {
    render(Page);
    panelOpen.value = true;
    await flushTimers();
    screen.getByRole('button', { name: PANEL_BUTTON }).focus();
    panelOpen.value = false;
    await flushTimers();
    expect(document.body).toHaveFocus();
  });

  it('leaves focus on the page heading when it took focus after the panel closed', async () => {
    await openPanelFromOpener();
    const heading = screen.getByRole('heading', { name: HEADING });
    heading.setAttribute('tabindex', '-1');
    panelOpen.value = false;
    await nextTick();
    heading.focus();
    await new Promise(resolve => setTimeout(resolve));
    expect(heading).toHaveFocus();
  });
});

describe('SidePanelModal dialog semantics', () => {
  it('is a modal dialog named by the ariaLabel prop', () => {
    render(TitledPanel, { props: { ariaLabel: LABEL } });
    const dialog = screen.getByRole('dialog', { name: LABEL });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
  });

  it('is named by the header heading when no ariaLabel is given', () => {
    render(TitledPanel);
    expect(screen.getByRole('dialog', { name: FIRST_TITLE })).toBeInTheDocument();
  });

  it("keeps the header heading's own id", () => {
    render(TitledPanel, { props: { headingId: 'existing-id' } });
    expect(screen.getByRole('heading', { name: FIRST_TITLE })).toHaveAttribute('id', 'existing-id');
  });

  it('is named by a header heading that replaces the first one', async () => {
    const { updateProps } = render(TitledPanel);
    await updateProps({ showSecond: true });
    expect(screen.getByRole('dialog', { name: SECOND_TITLE })).toBeInTheDocument();
  });
});
