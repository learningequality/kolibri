import { defineComponent, h } from 'vue';
import { render, screen, waitFor } from '@testing-library/vue';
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
  const Parent = defineComponent({
    setup() {
      useBaseSearch(searchOptions);
      return () => h(SearchChips, { props: { searchTerms } });
    },
  });
  return render(Parent);
}

describe('SearchChips', () => {
  beforeEach(() => {
    ContentNodeResource.list = jest.fn(() => Promise.resolve({ labels: { languages: [SPANISH] } }));
    useUser.mockImplementation(() => useUserMock());
    useRoute.mockReturnValue({ query: {} });
    useRouter.mockReturnValue({ push: jest.fn(() => Promise.resolve()) });
  });

  it('labels each chip with its term name', () => {
    renderChips({ learning_activities: { watch: true }, keywords: KEYWORDS });
    const chips = screen.getAllByTestId('search-chip');
    expect(chips).toHaveLength(2);
    expect(chips[0]).toHaveTextContent(coreStrings.watch$());
    expect(chips[1]).toHaveTextContent(KEYWORDS);
  });

  it('labels a language chip with the language name', async () => {
    renderChips({ languages: { [SPANISH.id]: true } }, { searchLanguages: true });
    await waitFor(() =>
      expect(screen.getByTestId('search-chip')).toHaveTextContent(SPANISH.lang_name),
    );
  });
});
