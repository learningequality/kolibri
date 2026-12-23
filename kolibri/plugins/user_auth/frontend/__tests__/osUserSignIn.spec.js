import { render, screen } from '@testing-library/vue';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import { isNavigationFailure, NavigationFailureType } from 'vue-router';
import router from 'kolibri/router';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line import-x/named
import { ERROR_CONSTANTS, LoginErrors } from 'kolibri/constants';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { OptionsForSignIn } from 'kolibri-common/constants/Auth';
import routes from '../routes';
import useAuthFlow from '../composables/useAuthFlow';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/composables/useSnackbar');
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: {
    allowRemoteAccess: true,
    oidcProviderEnabled: false,
    allowGuestAccess: false,
    deviceUnusableReason: null,
  },
}));

const FACILITY_A = { id: 'fac-a', name: 'Facility A' };
const FACILITY_B = { id: 'fac-b', name: 'Facility B' };
const PICTURE_PASSWORD_CONFIG = { picture_password_settings: { icon_style: 'colorful' } };

function facilitiesRequested() {
  return new Set(
    client.mock.calls
      .map(([{ params = {} }]) => params.facility || params.facility_id)
      .filter(Boolean),
  );
}

function mockServer(osUser) {
  urls.__echoUrls();
  client.mockImplementation(async ({ url, params = {} }) => {
    if (url.includes('session')) {
      throw {
        response: {
          status: 400,
          data: [{ id: ERROR_CONSTANTS.MISSING_PASSWORD, metadata: osUser }],
        },
      };
    }
    if (url.includes('facilityusername')) {
      return { data: { results: [{ username: `learner-of-${params.facility}` }], more: null } };
    }
    if (url.includes('facilitydataset')) {
      return { data: [PICTURE_PASSWORD_CONFIG] };
    }
    if (url.includes('facility')) {
      return { data: [FACILITY_A, FACILITY_B] };
    }
    throw new Error(`unexpected ${url}`);
  });
}

let vueRouter;

async function launchSignIn({ osUser, saved }) {
  Object.entries(saved).forEach(([key, value]) => window.localStorage.setItem(key, value));
  const login = jest.fn().mockResolvedValue({ error: LoginErrors.PASSWORD_MISSING });
  useUser.mockImplementation(() =>
    useUserMock({ isAppContext: true, isUserLoggedIn: false, userFacilityId: null, login }),
  );
  mockServer(osUser);

  const { initializeFlow } = useAuthFlow();
  vueRouter.beforeEach(async (to, from, next) => {
    await initializeFlow();
    next();
  });
  render({ template: '<router-view />' }, { router: vueRouter });
  await vueRouter.push('/').catch(error => {
    if (!isNavigationFailure(error, NavigationFailureType.redirected)) {
      throw error;
    }
  });
  await global.flushPromises();
  return { login };
}

describe('signed-out OS user in another facility than the saved one', () => {
  beforeAll(() => {
    router.initRouter({ mode: 'abstract' });
    vueRouter = router.initRoutes(routes);
  });

  it('opens their own form, keeping the saved facility and picture sign-in', async () => {
    const { login } = await launchSignIn({
      osUser: { username: 'admin', facility: FACILITY_B.id },
      saved: { facilityId: FACILITY_A.id, signInMethod: OptionsForSignIn.PICTURE_PASSWORD },
    });

    expect(vueRouter.currentRoute.path).toBe('/signin');
    expect(login).toHaveBeenCalledWith(
      expect.objectContaining({ username: 'admin', facility: FACILITY_B.id }),
    );
    expect(await screen.findByLabelText(coreStrings.passwordLabel$())).toBeInTheDocument();
    expect(window.localStorage.getItem('facilityId')).toBe(FACILITY_A.id);
    expect(window.localStorage.getItem('signInMethod')).toBe(OptionsForSignIn.PICTURE_PASSWORD);
    expect(facilitiesRequested()).toEqual(new Set([FACILITY_B.id]));
  });
});
