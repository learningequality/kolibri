import { reactive } from 'vue';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import { KolibriStudioId } from '../../constants';
import { setCurrentDevice } from '../useDevices';
import useLanguageFilter from '../useLanguageFilter';

const PEER_ID = 'peer-instance-id';

const mockStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockStore ? mockStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockStore[key] = value;
  }),
}));

jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: {
    studioDevice: {
      base_url: 'https://studio.example',
      instance_id: 'studio-instance-id',
      kolibri_version: '0.16.0',
    },
  },
}));

jest.mock('kolibri/composables/useUser', () => {
  const { useUserMock } = jest.requireActual('kolibri/composables/__mocks__/useUser');
  return {
    __esModule: true,
    default: () =>
      useUserMock({ isUserLoggedIn: true, currentUserId: 'user-1', canManageContent: true }),
  };
});

jest.mock('kolibri-common/apiResources/NetworkLocationResource', () => ({
  NetworkLocationResource: { retrieve: jest.fn(), list: jest.fn() },
}));

const mockRoute = reactive({ name: 'LIBRARY', params: {}, query: {} });
jest.mock('vue-router/composables', () => ({
  useRoute: () => mockRoute,
  useRouter: jest.fn(),
}));

function setRoute({ params = {}, query = {} } = {}) {
  mockRoute.params = params;
  mockRoute.query = query;
}

function peer(version) {
  return { instance_id: PEER_ID, kolibri_version: version, base_url: 'http://peer' };
}

async function routeToPeer(version) {
  NetworkLocationResource.retrieve.mockResolvedValue(peer(version));
  await setCurrentDevice(PEER_ID);
  setRoute({ params: { deviceId: PEER_ID } });
}

describe('useLanguageFilter', () => {
  beforeEach(() => {
    Object.keys(mockStore).forEach(key => delete mockStore[key]);
    mockStore['languagePreference_user-1'] = 'es';
    jest.clearAllMocks();
    setRoute();
  });

  describe('baseLanguages', () => {
    it("is the route's value over the stored one", () => {
      setRoute({ query: { base_languages: 'fr' } });
      expect(useLanguageFilter().baseLanguages.value).toBe('fr');
    });

    it('is the stored value when the route has none', () => {
      expect(useLanguageFilter().baseLanguages.value).toBe('es');
    });

    it("keeps the route's all-languages value", () => {
      setRoute({ query: { base_languages: '' } });
      expect(useLanguageFilter().baseLanguages.value).toBe('');
    });
  });

  describe('baseLanguageFilterParams', () => {
    it('is empty for the all-languages value', () => {
      setRoute({ query: { base_languages: '' } });
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({});
    });

    it('carries the value on the local device', () => {
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({ base_languages: 'es' });
    });

    it('is empty on a peer older than 0.21', async () => {
      await routeToPeer('0.20.3');
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({});
    });

    it('carries the value on a 0.21 peer', async () => {
      await routeToPeer('0.21.0');
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({ base_languages: 'es' });
    });

    it('carries the value on a 0.21 prerelease peer', async () => {
      await routeToPeer('0.21.0-beta1');
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({ base_languages: 'es' });
    });

    it('is empty while the routed peer has not loaded', async () => {
      await routeToPeer('0.21.0');
      setRoute({ params: { deviceId: 'another-peer' } });
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({});
    });

    it('carries the value on Studio whatever version it reports', async () => {
      await setCurrentDevice(KolibriStudioId);
      setRoute({ params: { deviceId: KolibriStudioId } });
      expect(useLanguageFilter().baseLanguageFilterParams.value).toEqual({ base_languages: 'es' });
    });
  });

  describe('getBaseLanguageFilterParams', () => {
    it('gates each device record on its version, except Studio', () => {
      const { getBaseLanguageFilterParams } = useLanguageFilter();
      expect(getBaseLanguageFilterParams(peer('0.20.3'))).toEqual({});
      expect(getBaseLanguageFilterParams(peer('0.21.0'))).toEqual({ base_languages: 'es' });
      expect(
        getBaseLanguageFilterParams({ instance_id: KolibriStudioId, kolibri_version: '0.16.0' }),
      ).toEqual({ base_languages: 'es' });
      expect(getBaseLanguageFilterParams(undefined)).toEqual({ base_languages: 'es' });
    });
  });
});
