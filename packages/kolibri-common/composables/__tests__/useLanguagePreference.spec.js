import Lockr from 'lockr';
// eslint-disable-next-line import-x/named
import useUser, { useUserMock } from 'kolibri/composables/useUser';

let useLanguagePreference;

const mockStore = {};
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockStore ? mockStore[key] : missing)),
  set: jest.fn((key, value) => {
    mockStore[key] = value;
  }),
}));

const mockI18n = { currentLanguage: 'en' };
jest.mock('kolibri/utils/i18n', () => {
  const actual = jest.requireActual('kolibri/utils/i18n');
  return {
    __esModule: true,
    ...actual,
    get currentLanguage() {
      return mockI18n.currentLanguage;
    },
  };
});

jest.mock('kolibri/composables/useUser');

function signIn(userId) {
  useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true, currentUserId: userId }));
}

function signOut() {
  useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: false, currentUserId: null }));
}

describe('useLanguagePreference', () => {
  beforeEach(() => {
    jest.isolateModules(() => {
      // eslint-disable-next-line global-require
      useLanguagePreference = require('../useLanguagePreference').default;
    });
    Object.keys(mockStore).forEach(key => delete mockStore[key]);
    jest.clearAllMocks();
    mockI18n.currentLanguage = 'en';
    signIn('user-1');
  });

  it('seeds the base code of the interface language when nothing is stored', () => {
    mockI18n.currentLanguage = 'es-419';
    const { languagePreference } = useLanguagePreference();
    expect(languagePreference.value).toBe('es');
  });

  it('does not write the seed to localStorage on read', () => {
    useLanguagePreference();
    expect(Lockr.set).not.toHaveBeenCalled();
  });

  it('keeps separate preferences for each user', () => {
    signIn('user-1');
    useLanguagePreference().storeLanguagePreference('fr');
    signIn('user-2');
    useLanguagePreference().storeLanguagePreference('de');

    signIn('user-1');
    expect(useLanguagePreference().languagePreference.value).toBe('fr');
    signIn('user-2');
    expect(useLanguagePreference().languagePreference.value).toBe('de');
  });

  it('reads and writes the per-user localStorage key', () => {
    mockStore['languagePreference_user-1'] = 'sw';
    const { languagePreference, storeLanguagePreference } = useLanguagePreference();
    expect(languagePreference.value).toBe('sw');

    storeLanguagePreference('fr');
    expect(Lockr.set).toHaveBeenCalledWith('languagePreference_user-1', 'fr');
    expect(useLanguagePreference().languagePreference.value).toBe('fr');
  });

  it('stores and reads back the all-languages value', () => {
    useLanguagePreference().storeLanguagePreference('');
    expect(useLanguagePreference().languagePreference.value).toBe('');
  });

  it('shares a change with every other caller', () => {
    const { languagePreference } = useLanguagePreference();
    useLanguagePreference().storeLanguagePreference('fr');
    expect(languagePreference.value).toBe('fr');
  });

  it('reads a value another bundle stored since the last call', () => {
    const { languagePreference } = useLanguagePreference();
    mockStore['languagePreference_user-1'] = 'sw';
    useLanguagePreference();
    expect(languagePreference.value).toBe('sw');
  });

  it('reseeds when the stored value is not a string', () => {
    mockStore['languagePreference_user-1'] = ['fr'];
    expect(useLanguagePreference().languagePreference.value).toBe('en');
  });

  describe('for a guest', () => {
    beforeEach(() => {
      signOut();
    });

    it('seeds from the interface language', () => {
      mockI18n.currentLanguage = 'fr-fr';
      expect(useLanguagePreference().languagePreference.value).toBe('fr');
    });

    it('updates the preference without writing to localStorage', () => {
      const { languagePreference, storeLanguagePreference } = useLanguagePreference();
      storeLanguagePreference('de');
      expect(languagePreference.value).toBe('de');
      expect(Lockr.set).not.toHaveBeenCalled();
    });

    it('shares a change with later callers', () => {
      useLanguagePreference().storeLanguagePreference('sw');
      expect(useLanguagePreference().languagePreference.value).toBe('sw');
    });
  });
});
