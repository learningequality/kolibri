import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import LanguageFilterEmptyMessage, {
  languageFilterEmptyMessageStrings,
} from '../LanguageFilterEmptyMessage.vue';

const {
  noChannelsTitle$,
  noResourcesTitle$,
  languageFilterAppliedDescription$,
  showAllLanguagesAction$,
} = languageFilterEmptyMessageStrings;

function renderMessage(context = 'channels') {
  const showAllLanguages = jest.fn();
  render(LanguageFilterEmptyMessage, { props: { context, showAllLanguages } });
  return { showAllLanguages };
}

describe('LanguageFilterEmptyMessage', () => {
  it.each([
    ['channels', noChannelsTitle$],
    ['resources', noResourcesTitle$],
  ])('titles the %s it replaces', (context, title$) => {
    renderMessage(context);
    expect(screen.getByTestId('language-filter-empty-title')).toHaveTextContent(title$());
  });

  it('says the language preference is being applied', () => {
    renderMessage();
    expect(screen.getByTestId('language-filter-empty-description')).toHaveTextContent(
      languageFilterAppliedDescription$(),
    );
  });

  it('calls showAllLanguages once when its button is reached with Tab and activated with Enter', async () => {
    const { showAllLanguages } = renderMessage();
    const button = screen.getByRole('button', { name: showAllLanguagesAction$() });

    await userEvent.tab();
    expect(button).toHaveFocus();
    await userEvent.keyboard('{Enter}');

    expect(showAllLanguages).toHaveBeenCalledTimes(1);
  });
});
