import { render, screen, fireEvent, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import AppBarPage from '../index.vue';
import AppBar from '../internal/AppBar.vue';
import SideNav from '../internal/SideNav.vue';

const { openNav$ } = crossComponentTranslator(AppBar);
const { navigationLabel$, closeNav$ } = crossComponentTranslator(SideNav);

function getMenuButton() {
  return screen.getByRole('button', { name: openNav$() });
}

function queryNav() {
  return screen.queryByRole('navigation', { name: navigationLabel$() });
}

async function renderPage() {
  render(AppBarPage, { routes: [] });
  await global.flushPromises();
}

function expectFocusInOpenNav() {
  const nav = queryNav();
  expect(nav).toBeInTheDocument();
  expect(nav).toContainElement(document.activeElement);
}

async function openNavByKeyboard() {
  getMenuButton().focus();
  await userEvent.keyboard('{Enter}');
  await global.flushPromises();
  expectFocusInOpenNav();
}

describe('AppBarPage side nav focus', () => {
  it('focuses the menu button when Esc closes a nav opened from it by keyboard', async () => {
    await renderPage();
    await openNavByKeyboard();

    await userEvent.keyboard('{Escape}');
    await global.flushPromises();

    expect(getMenuButton()).toHaveFocus();
    expect(queryNav()).not.toBeInTheDocument();
  });

  it('focuses the menu button when Esc closes a nav opened without focusing it', async () => {
    await renderPage();
    await fireEvent.click(getMenuButton());
    await global.flushPromises();
    expectFocusInOpenNav();

    await userEvent.keyboard('{Escape}');
    await global.flushPromises();

    expect(getMenuButton()).toHaveFocus();
  });

  it('focuses the menu button when Enter on Close navigation closes the nav', async () => {
    await renderPage();
    await openNavByKeyboard();

    screen.getByRole('button', { name: closeNav$() }).focus();
    await userEvent.keyboard('{Enter}');
    await global.flushPromises();

    expect(getMenuButton()).toHaveFocus();
    expect(queryNav()).not.toBeInTheDocument();
  });

  it('leaves focus off the menu button when a backdrop click closes the nav', async () => {
    await renderPage();
    await openNavByKeyboard();

    await fireEvent.click(
      within(screen.getByTestId('side-nav-backdrop')).getByRole('presentation'),
    );
    await global.flushPromises();

    expect(getMenuButton()).not.toHaveFocus();
    expect(queryNav()).not.toBeInTheDocument();
  });
});
