import { defineComponent, h } from 'vue';
import { render, screen, waitFor, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import { Categories, ContentLevels, LearningActivities } from 'kolibri/constants';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import { useRoute, useRouter } from 'vue-router/composables'; // eslint-disable-line
import useBaseSearch from 'kolibri-common/composables/useBaseSearch';
import SearchChips from '../SearchChips.vue';

jest.mock('kolibri/composables/useUser');
jest.mock('vue-router/composables', () => ({
  useRoute: jest.fn(),
  useRouter: jest.fn(),
}));

const KEYWORDS = 'algebra';
const SPANISH = { id: 'es', lang_name: 'Español' };

function renderChips(searchTerms, searchOptions = {}) {
  const removeItem = jest.fn();
  const clearSearch = jest.fn();
  const Parent = defineComponent({
    setup() {
      useBaseSearch(searchOptions);
      return () => h(SearchChips, { props: { searchTerms }, on: { removeItem, clearSearch } });
    },
  });
  render(Parent);
  return { removeItem, clearSearch };
}

function removeButton(chip) {
  return within(chip).getByRole('button', { name: coreStrings.removeAction$() });
}

describe('SearchChips', () => {
  beforeEach(() => {
    ContentNodeResource.list = jest.fn(() => Promise.resolve({ labels: { languages: [SPANISH] } }));
    useUser.mockImplementation(() => useUserMock());
    useRoute.mockReturnValue({ query: {} });
    useRouter.mockReturnValue({ push: jest.fn(() => Promise.resolve()) });
  });

  it('renders one chip for each selected value across all terms', () => {
    renderChips({
      learning_activities: { [LearningActivities.WATCH]: true, [LearningActivities.READ]: true },
      categories: { [Categories.SCHOOL]: true },
      keywords: KEYWORDS,
    });
    expect(screen.getAllByTestId('search-chip')).toHaveLength(4);
  });

  it('renders no chips for empty terms or empty keywords', () => {
    renderChips({ learning_activities: {}, categories: {}, keywords: '' });
    expect(screen.queryAllByTestId('search-chip')).toHaveLength(0);
  });

  it('labels each chip with the name of the label id', () => {
    renderChips({
      learning_activities: { [LearningActivities.WATCH]: true },
      categories: { [Categories.SCHOOL]: true },
      grade_levels: { [ContentLevels.LOWER_PRIMARY]: true },
      keywords: KEYWORDS,
    });
    const chips = screen.getAllByTestId('search-chip');
    expect(chips[0]).toHaveTextContent(coreStrings.watch$());
    expect(chips[1]).toHaveTextContent(coreStrings.school$());
    expect(chips[2]).toHaveTextContent(coreStrings.lowerPrimary$());
    expect(chips[3]).toHaveTextContent(KEYWORDS);
  });

  it('labels a language chip with the language name', async () => {
    renderChips({ languages: { [SPANISH.id]: true } }, { searchLanguages: true });
    await waitFor(() =>
      expect(screen.getByTestId('search-chip')).toHaveTextContent(SPANISH.lang_name),
    );
  });

  it('emits removeItem with the chip and isLast false while other chips remain', async () => {
    const { removeItem } = renderChips({
      learning_activities: { [LearningActivities.WATCH]: true },
      keywords: KEYWORDS,
    });
    await userEvent.click(removeButton(screen.getAllByTestId('search-chip')[0]));
    expect(removeItem).toHaveBeenCalledWith(
      { key: 'learning_activities', value: LearningActivities.WATCH, text: coreStrings.watch$() },
      { isLast: false },
    );
  });

  it('emits removeItem with isLast true for the last chip', async () => {
    const { removeItem } = renderChips({ keywords: KEYWORDS });
    await userEvent.click(removeButton(screen.getByTestId('search-chip')));
    expect(removeItem).toHaveBeenCalledWith(
      { key: 'keywords', value: KEYWORDS, text: KEYWORDS },
      { isLast: true },
    );
  });

  it('emits clearSearch from "Clear all"', async () => {
    const { clearSearch } = renderChips({ keywords: KEYWORDS });
    await userEvent.click(screen.getByText(coreStrings.clearAllAction$()));
    expect(clearSearch).toHaveBeenCalledTimes(1);
  });
});
