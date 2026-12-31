import { nextTick } from 'vue';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/vue';
import VueRouter from 'vue-router';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import FacilityUserResource from 'kolibri-common/apiResources/FacilityUserResource';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import ProfileEditPage, { pageTitleStrings } from '../ProfileEditPage';
import { languageSelectStrings } from '../LanguageSelect';
import makeStore from '../../__tests__/utils/makeStore';

jest.mock('kolibri/composables/useUser');
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: { baseLanguageLabels: [{ id: 'en', lang_name: 'English' }] },
}));

const { editProfileHeader$ } = pageTitleStrings;
const { languageLabel$, saveAction$, cancelAction$, fullNameLabel$ } = coreStrings;
const { languageHelperText$ } = languageSelectStrings;

const STORAGE_KEY = 'languagePreference_user-1';

async function renderPage() {
  const router = new VueRouter({ mode: 'abstract' });
  router.getRoute = name => ({ path: `/${name}` });
  render(ProfileEditPage, { store: makeStore(), routes: router });
  await waitFor(() =>
    expect(screen.getByRole('textbox', { name: fullNameLabel$() })).toHaveValue('Ada'),
  );
  return router;
}

function languageField() {
  return screen.getByRole('group', { name: languageLabel$() });
}

async function toggleLanguage(name) {
  await fireEvent.click(within(languageField()).getByText(languageLabel$()));
  await fireEvent.click(await screen.findByText(name));
}

function clickSave() {
  return fireEvent.click(screen.getByRole('button', { name: saveAction$() }));
}

describe('ProfileEditPage', () => {
  beforeEach(() => {
    localStorage.removeItem(STORAGE_KEY);
    useUser.mockImplementation(() =>
      useUserMock({
        isUserLoggedIn: true,
        currentUserId: 'user-1',
        isLearner: false,
        setSession: jest.fn(),
      }),
    );
    jest.spyOn(FacilityUserResource, 'retrieve').mockResolvedValue({
      full_name: 'Ada',
      username: 'ada',
      gender: 'FEMALE',
      birth_year: '1990',
    });
    jest.spyOn(FacilityUserResource, 'update').mockResolvedValue({});
    jest.spyOn(ContentNodeResource, 'list').mockResolvedValue({
      labels: {
        base_languages: [
          { id: 'en', lang_name: 'English' },
          { id: 'es', lang_name: 'Español' },
        ],
      },
    });
  });

  it('titles the tab with its visible header, the only h1', async () => {
    document.title = '';
    await renderPage();
    await nextTick();
    expect(document.title).toBe(`${editProfileHeader$()} - Kolibri`);
    const headings = screen.queryAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(editProfileHeader$());
  });

  it('describes the language field with its helper text', async () => {
    await renderPage();
    expect(languageField()).toHaveAccessibleDescription(languageHelperText$());
  });

  it('tags a name with the two-letter code HTML needs', async () => {
    const HAUSA = { id: 'hau', lang_name: 'Hausa' };
    ContentNodeResource.list.mockResolvedValue({ labels: { base_languages: [HAUSA] } });
    await renderPage();
    await fireEvent.click(within(languageField()).getByText(languageLabel$()));
    expect(await screen.findByText(HAUSA.lang_name)).toHaveAttribute('lang', 'ha');
  });

  it('unselects a language the library lacks but still lists it', async () => {
    ContentNodeResource.list.mockResolvedValue({
      labels: { base_languages: [{ id: 'es', lang_name: 'Español' }] },
    });
    const absentLanguage = 'English';
    useLanguagePreference().storeLanguagePreference('en');
    const router = await renderPage();
    await fireEvent.click(within(languageField()).getByText(languageLabel$()));
    const absentOption = () =>
      screen.getAllByRole('listitem').find(option => within(option).queryByText(absentLanguage));
    await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(2));
    await fireEvent.click(absentOption());
    expect(absentOption()).toHaveTextContent(absentLanguage);
    await clickSave();
    await waitFor(() => expect(router.currentRoute.path).toBe('/PROFILE'));
    expect(useLanguagePreference().languagePreference.value).toBe('');
  });

  it('saves a language change along with the server-held fields', async () => {
    const router = await renderPage();
    await fireEvent.update(screen.getByRole('textbox', { name: fullNameLabel$() }), 'Ada L');
    await toggleLanguage('Español');
    await clickSave();
    await waitFor(() => expect(router.currentRoute.path).toBe('/PROFILE'));
    expect(useLanguagePreference().languagePreference.value).toBe('en,es');
    expect(FacilityUserResource.update).toHaveBeenCalledWith('user-1', { full_name: 'Ada L' });
  });

  it('discards a language change on cancel', async () => {
    useLanguagePreference().storeLanguagePreference('en');
    const router = await renderPage();
    await toggleLanguage('Español');
    await fireEvent.click(screen.getByRole('button', { name: cancelAction$() }));
    expect(router.currentRoute.path).toBe('/PROFILE');
    expect(useLanguagePreference().languagePreference.value).toBe('en');
  });

  it('keeps following the interface language when only another field changes', async () => {
    const router = await renderPage();
    await fireEvent.update(screen.getByRole('textbox', { name: fullNameLabel$() }), 'Ada L');
    await clickSave();
    await waitFor(() => expect(router.currentRoute.path).toBe('/PROFILE'));
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('keeps the old language when the server rejects the other changes', async () => {
    useLanguagePreference().storeLanguagePreference('en');
    FacilityUserResource.update.mockRejectedValue({
      response: { status: 400, data: [{ id: 'USERNAME_ALREADY_EXISTS', metadata: {} }] },
    });
    await renderPage();
    await fireEvent.update(screen.getByRole('textbox', { name: fullNameLabel$() }), 'Ada L');
    await toggleLanguage('Español');
    await clickSave();
    await waitFor(() => expect(FacilityUserResource.update).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByRole('button', { name: saveAction$() })).toBeEnabled());
    expect(useLanguagePreference().languagePreference.value).toBe('en');
  });
});
