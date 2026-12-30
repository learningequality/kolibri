import { render, screen, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import flushPromises from 'flush-promises';
import VueRouter from 'vue-router';
import pluginData from 'kolibri-plugin-data';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import useBaseSearch from 'kolibri-common/composables/useBaseSearch';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { PageNames } from '../../../constants';
import { currentDevice } from '../../../composables/currentDeviceData';
import LanguagePreferenceChip, { languagePreferenceChipStrings } from '../LanguagePreferenceChip';

const PEER_ID = 'peer-id';
const STORAGE_KEY = 'languagePreference_user-1';

const mockLockrStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockLockrStore ? mockLockrStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockLockrStore[key] = value;
  }),
}));
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: { baseLanguageLabels: [{ id: 'eu', lang_name: 'euskara, euskera' }] },
}));
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri/composables/useUser', () => {
  const { useUserMock } = jest.requireActual('kolibri/composables/__mocks__/useUser');
  return {
    __esModule: true,
    default: () => useUserMock({ isUserLoggedIn: true, currentUserId: 'user-1' }),
  };
});

const ENGLISH = { id: 'en', lang_name: 'English' };
const SPANISH = { id: 'es', lang_name: 'Español' };
const ARABIC = { id: 'ar', lang_name: 'العربية' };
const BASQUE = pluginData.baseLanguageLabels[0];

const { selectedLanguagesLabel$, allLanguagesLabel$, unfilteredLibraryNotice$ } =
  languagePreferenceChipStrings;

const router = new VueRouter({
  routes: [{ path: '/library/:deviceId?', name: PageNames.LIBRARY }],
});

const Library = {
  components: { LanguagePreferenceChip },
  setup() {
    useBaseSearch({});
  },
  template: '<LanguagePreferenceChip />',
};

async function renderChip({ base_languages = 'en', labels = {}, params = {} } = {}) {
  ContentNodeResource.list.mockResolvedValue({
    labels: { base_languages: [ENGLISH, SPANISH, ARABIC], ...labels },
  });
  await router
    .replace({ name: PageNames.LIBRARY, params, query: { base_languages } })
    .catch(() => {});
  render(Library, { routes: router });
  await flushPromises();
}

function chip(...names) {
  const name = names.length
    ? selectedLanguagesLabel$({ languages: names.join(', ') })
    : allLanguagesLabel$();
  return screen.getByRole('button', { name });
}

async function openModal() {
  await userEvent.click(screen.getByRole('button'));
  return within(screen.getByRole('dialog'));
}

function options(modal) {
  return modal
    .getAllByRole('checkbox')
    .map(checkbox => [checkbox.labels[0].textContent.trim(), checkbox.checked]);
}

function confirm(modal) {
  return userEvent.click(modal.getByRole('button', { name: coreStrings.continueAction$() }));
}

describe('LanguagePreferenceChip', () => {
  beforeEach(() => {
    useKResponsiveWindow.mockReturnValue({
      windowIsSmall: false,
      windowHeight: 800,
      windowWidth: 1000,
    });
    for (const key in mockLockrStore) {
      delete mockLockrStore[key];
    }
    currentDevice.value = null;
  });

  it('applies and stores the languages confirmed in the modal', async () => {
    await renderChip();
    const modal = await openModal();
    expect(options(modal)).toEqual([
      [ENGLISH.lang_name, true],
      [SPANISH.lang_name, false],
      [ARABIC.lang_name, false],
    ]);
    await userEvent.click(modal.getByRole('checkbox', { name: ARABIC.lang_name }));
    await confirm(modal);
    await flushPromises();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(router.currentRoute.query.base_languages).toBe('en,ar');
    expect(mockLockrStore[STORAGE_KEY]).toBe('en,ar');
    expect(chip(ENGLISH.lang_name, ARABIC.lang_name)).toBeInTheDocument();
  });

  it('keeps the previous languages when an edit is cancelled', async () => {
    await renderChip();
    const modal = await openModal();
    await userEvent.click(modal.getByRole('checkbox', { name: SPANISH.lang_name }));
    await userEvent.click(modal.getByRole('button', { name: coreStrings.cancelAction$() }));
    expect(router.currentRoute.query.base_languages).toBe('en');
    expect(mockLockrStore).toEqual({});
    expect(options(await openModal())).toContainEqual([SPANISH.lang_name, false]);
  });

  it('records all languages when every language is unchecked', async () => {
    await renderChip();
    const modal = await openModal();
    await userEvent.click(modal.getByRole('checkbox', { name: ENGLISH.lang_name }));
    await confirm(modal);
    await flushPromises();
    expect(router.currentRoute.query.base_languages).toBe('');
    expect(mockLockrStore[STORAGE_KEY]).toBe('');
    expect(chip()).toHaveTextContent(coreStrings.languageLabel$());
  });

  it('lists a language once when the library holds several of its variants', async () => {
    await renderChip({
      labels: {
        base_languages: [SPANISH],
        languages: [
          { id: 'es-419', lang_name: 'Español' },
          { id: 'es-ES', lang_name: 'Español (España)' },
          { id: 'es-MX', lang_name: 'Español (México)' },
        ],
      },
      base_languages: 'es',
    });
    expect(options(await openModal())).toEqual([[SPANISH.lang_name, true]]);
  });

  it('names a language in effect that the library lacks, and lets it be unchecked', async () => {
    await renderChip({ base_languages: 'en,eu' });
    expect(chip(ENGLISH.lang_name, BASQUE.lang_name)).toBeInTheDocument();
    const modal = await openModal();
    await userEvent.click(modal.getByRole('checkbox', { name: BASQUE.lang_name }));
    await confirm(modal);
    await flushPromises();
    expect(router.currentRoute.query.base_languages).toBe('en');
  });

  it('tags each name with a valid language, and leaves a code that has none untagged', async () => {
    const HAUSA = { id: 'hau', lang_name: 'Hausa' };
    const INVALID_CODE = 'foo_bar';
    await renderChip({
      labels: { base_languages: [HAUSA] },
      base_languages: `hau,${INVALID_CODE}`,
    });
    const button = within(chip(INVALID_CODE, HAUSA.lang_name));
    expect(button.getByText(HAUSA.lang_name)).toHaveAttribute('lang', 'ha');
    expect(button.getByText(INVALID_CODE)).not.toHaveAttribute('lang');
    const modal = await openModal();
    expect(modal.getByText(HAUSA.lang_name)).toHaveAttribute('lang', 'ha');
    expect(modal.getByText(INVALID_CODE)).not.toHaveAttribute('lang');
  });

  it('closes the modal when Back leaves the search behind it', async () => {
    await renderChip();
    await openModal();
    await router.push({ name: PageNames.LIBRARY, query: { base_languages: 'es' } });
    await flushPromises();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('says that a peer which cannot filter shows every language', async () => {
    currentDevice.value = { id: PEER_ID, instance_id: PEER_ID, kolibri_version: '0.20.0' };
    await renderChip({ params: { deviceId: PEER_ID } });
    expect(screen.getByTestId('unfiltered-library-notice')).toHaveTextContent(
      unfilteredLibraryNotice$(),
    );
  });
});
