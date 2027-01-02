import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import FacilityUserResource from 'kolibri-common/apiResources/FacilityUserResource';
import { mount, RouterLinkStub, createLocalVue, enableAutoDestroy } from '@vue/test-utils';
import { render, screen, waitFor, within } from '@testing-library/vue';
import { nextTick, ref } from 'vue';
import VueRouter from 'vue-router';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import { UserKinds } from 'kolibri/constants';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import { PicturePasswordIconStyle } from 'kolibri-common/constants/Auth';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import ProfilePage, { pageTitleStrings } from '../index';
import makeStore from '../../../__tests__/utils/makeStore';
import useOnMyOwnSetup, {
  // eslint-disable-next-line import-x/named
  useOnMyOwnSetupMock,
} from '../../../composables/useOnMyOwnSetup';
import useFacilities, { useFacilitiesMock } from 'kolibri-common/composables/useFacilities'; // eslint-disable-line
import useFacility, { useFacilityMock } from 'kolibri-common/composables/useFacility'; // eslint-disable-line

jest.mock('../../../composables/useOnMyOwnSetup');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/urls');
jest.mock('kolibri-common/composables/useFacilities');
jest.mock('kolibri-common/composables/useFacility');
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: { baseLanguageLabels: [{ id: 'en', lang_name: 'English' }] },
}));

const { fullNameLabel$, languageLabel$, profileLabel$ } = coreStrings;
const { changePasswordPrompt$ } = createTranslator(ProfilePage.name, ProfilePage.$trs);

jest.spyOn(FacilityUserResource, 'retrieve').mockResolvedValue({});
jest.spyOn(ContentNodeResource, 'list').mockResolvedValue({
  labels: { base_languages: [{ id: 'sw', lang_name: 'Kiswahili' }] },
});

const localVue = createLocalVue();
localVue.use(VueRouter);

const router = new VueRouter();
router.getRoute = () => {};

function makeWrapper() {
  const store = makeStore();
  useFacilities.mockImplementation(() =>
    useFacilitiesMock({
      facilityConfig: { learner_can_edit_password: true },
    }),
  );
  return mount(ProfilePage, {
    store,
    localVue,
    router,
    stubs: {
      RouterLink: RouterLinkStub,
      AppBar: {
        name: 'AppBar',
        template: '<div></div>',
      },
    },
  });
}

describe('profilePage component', () => {
  enableAutoDestroy(afterEach);

  beforeAll(() => {
    useOnMyOwnSetup.mockImplementation(() => useOnMyOwnSetupMock({ onMyOwnSetup: true }));
    useKResponsiveWindow.mockImplementation(() => ({
      windowIsSmall: false,
    }));
    useUser.mockImplementation(() => useUserMock());
  });

  it('smoke test', () => {
    const wrapper = makeWrapper();
    expect(wrapper.exists()).toEqual(true);
  });
});

async function renderProfile({
  userKind = UserKinds.LEARNER,
  picturePasswordSettings = null,
  picturePassword = null,
} = {}) {
  useUser.mockImplementation(() =>
    useUserMock({
      isLearner: userKind === UserKinds.LEARNER,
      isCoach: userKind === UserKinds.COACH,
      isAdmin: userKind === UserKinds.ADMIN || userKind === UserKinds.SUPERUSER,
      isSuperuser: userKind === UserKinds.SUPERUSER,
    }),
  );
  useFacility.mockImplementation(() =>
    useFacilityMock({
      facilityConfig: ref({
        picture_password_settings: picturePasswordSettings,
        learner_can_edit_password: false,
      }),
    }),
  );
  FacilityUserResource.retrieve.mockResolvedValue({ picture_password: picturePassword });

  const localRouter = new VueRouter();
  localRouter.getRoute = () => '/';

  return render(ProfilePage, {
    store: makeStore(),
    routes: localRouter,
  });
}

describe('rendered page', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    useOnMyOwnSetup.mockImplementation(() => useOnMyOwnSetupMock({ onMyOwnSetup: false }));
    useKResponsiveWindow.mockImplementation(() => ({ windowIsSmall: false }));
    useFacilities.mockImplementation(() => useFacilitiesMock({ facilities: ref([]) }));
  });

  it('titles the tab User Profile, with Profile as the only h1', async () => {
    document.title = '';
    await renderProfile();
    await nextTick();
    expect(document.title).toBe(`${pageTitleStrings.documentTitle$()} - Kolibri`);
    const headings = screen.queryAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(profileLabel$());
  });

  it('fetches the facility and its config on mount', async () => {
    // Without this fetch the page-level facilityConfig is empty, which silently
    // disables every facility-config-driven row on the Profile (#14545 fallout).
    await renderProfile({ userKind: UserKinds.LEARNER });

    const { fetchFacilities, updateFacilityConfig } = useFacilityMock();
    expect(fetchFacilities).toHaveBeenCalled();
    expect(updateFacilityConfig).toHaveBeenCalled();
  });

  it("hides figcaption labels when the facility's show_icon_text is false", async () => {
    await renderProfile({
      userKind: UserKinds.LEARNER,
      picturePasswordSettings: {
        icon_style: PicturePasswordIconStyle.COLORFUL,
        show_icon_text: false,
      },
      picturePassword: '3.7.12',
    });

    const display = await screen.findByTestId('picture-password-display');
    const icons = screen.queryAllByTestId(/^picture-password-icon-/);
    expect(icons).toHaveLength(3);
    const captions = [...display.querySelectorAll('figcaption')];
    expect(captions).toHaveLength(3);
    expect(captions.every(el => el.classList.contains('visuallyhidden'))).toBe(true);
  });

  it('renders the empty-value placeholder when the learner has no picture_password', async () => {
    await renderProfile({
      userKind: UserKinds.LEARNER,
      picturePasswordSettings: {
        icon_style: PicturePasswordIconStyle.COLORFUL,
        show_icon_text: false,
      },
      picturePassword: null,
    });

    expect(await screen.findByTestId('picture-password-empty')).toBeInTheDocument();
    expect(screen.queryByTestId('picture-password-display')).not.toBeInTheDocument();
  });

  it('omits the picture password row when picture_password_settings is null', async () => {
    await renderProfile({
      userKind: UserKinds.LEARNER,
      picturePasswordSettings: null,
      picturePassword: null,
    });

    // Wait for the page to actually render before negative-asserting.
    await screen.findByText(fullNameLabel$());

    expect(screen.queryByTestId('picture-password-display')).not.toBeInTheDocument();
    expect(screen.queryByTestId('picture-password-empty')).not.toBeInTheDocument();
  });

  it('omits the picture password row for a coach in a picture-login facility', async () => {
    await renderProfile({
      userKind: UserKinds.COACH,
      picturePasswordSettings: {
        icon_style: PicturePasswordIconStyle.COLORFUL,
        show_icon_text: false,
      },
      picturePassword: null,
    });

    await screen.findByText(fullNameLabel$());

    expect(screen.queryByTestId('picture-password-display')).not.toBeInTheDocument();
    expect(screen.queryByTestId('picture-password-empty')).not.toBeInTheDocument();
  });

  it("shows figcaption labels when the facility's show_icon_text is true", async () => {
    await renderProfile({
      userKind: UserKinds.LEARNER,
      picturePasswordSettings: {
        icon_style: PicturePasswordIconStyle.COLORFUL,
        show_icon_text: true,
      },
      picturePassword: '3.7.12',
    });

    const display = await screen.findByTestId('picture-password-display');
    const captions = [...display.querySelectorAll('figcaption')];
    expect(captions).toHaveLength(3);
    expect(captions.every(el => !el.classList.contains('visuallyhidden'))).toBe(true);
  });

  it.each([UserKinds.COACH, UserKinds.ADMIN, UserKinds.SUPERUSER])(
    'shows the Change password button for a %s when learner_can_edit_password is false',
    async userKind => {
      await renderProfile({ userKind });

      await screen.findByText(fullNameLabel$());
      expect(screen.getByText(changePasswordPrompt$())).toBeVisible();
    },
  );

  describe('Language row', () => {
    function languageCell() {
      const row = screen
        .getAllByRole('row')
        .find(tr => within(tr).queryByRole('columnheader', { name: languageLabel$() }));
      return within(row).getByRole('cell');
    }

    it('names the preferred languages, including one the library lacks', async () => {
      useLanguagePreference().storeLanguagePreference('sw,en');
      await renderProfile();
      await waitFor(() => expect(languageCell()).toHaveTextContent(/^English, Kiswahili$/));
    });

    it('shows the empty-value placeholder when all languages are preferred', async () => {
      useLanguagePreference().storeLanguagePreference('');
      await renderProfile();
      await new Promise(resolve => setTimeout(resolve));
      expect(within(languageCell()).getByTestId('language-empty')).toBeInTheDocument();
    });
  });
});
