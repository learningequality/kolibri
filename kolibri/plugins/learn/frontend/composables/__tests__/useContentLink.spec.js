import { useRoute } from 'vue-router/composables'; // eslint-disable-line
import { validateLinkObject } from 'kolibri/utils/validators';
import { PageNames } from '../../constants';
import useContentLink from '../useContentLink';

jest.mock('vue-router/composables', () => ({
  useRoute: jest.fn(),
  useRouter: jest.fn(),
}));

const mockStore = { 'languagePreference_user-1': 'es' };
jest.mock('lockr', () => ({
  get: jest.fn((key, missing) => (key in mockStore ? mockStore[key] : missing)),
  set: jest.fn(),
}));

jest.mock('kolibri/composables/useUser', () => {
  const { useUserMock } = jest.requireActual('kolibri/composables/__mocks__/useUser');
  return {
    __esModule: true,
    default: () => useUserMock({ isUserLoggedIn: true, currentUserId: 'user-1' }),
  };
});

const name = 'test';
const query = {
  keyword: 'word',
  prevName: 'notatest',
  prevParams: encodeURI(JSON.stringify({ id: 'id' })),
  prevQuery: encodeURI(JSON.stringify({ search: 'this' })),
};
const params = { lesson: 'that' };

useRoute.mockReturnValue({ name, params, query });

const { genContentLinkBackLinkCurrentPage, genContentLinkKeepCurrentBackLink } = useContentLink();

describe('genContentLinkBackLinkCurrentPage', () => {
  const topicLink = genContentLinkBackLinkCurrentPage(19, false);
  const contentLink = genContentLinkBackLinkCurrentPage(88, true);

  describe('generating for a topic (isLeaf != true)', () => {
    it('returns a valid link object', () => {
      expect(validateLinkObject(topicLink)).toBeTruthy();
    });

    it('returns an object with name pointing to PageName.TOPICS_TOPIC', () => {
      expect(topicLink.name).toEqual(PageNames.TOPICS_TOPIC);
    });

    it('returns a params object with the passed id', () => {
      expect(topicLink.params.id).toEqual(19);
    });

    it('encodes params object in the query parameters', () => {
      expect(topicLink.query.prevParams).toEqual(encodeURI(JSON.stringify(params)));
    });

    it('encodes query object in the query parameters', () => {
      expect(topicLink.query.prevQuery).toEqual(encodeURI(JSON.stringify(query)));
    });

    it('encodes name in the query parameters', () => {
      expect(topicLink.query.prevName).toEqual(name);
    });
  });

  describe('generating for a topic (isLeaf == true)', () => {
    it('returns a valid link object', () => {
      expect(validateLinkObject(contentLink)).toBeTruthy();
    });

    it('returns an object with name pointing to PageName.TOPICS_CONTENT', () => {
      expect(contentLink.name).toEqual(PageNames.TOPICS_CONTENT);
    });

    it('returns a params object with the passed id', () => {
      expect(contentLink.params.id).toEqual(88);
    });

    it('encodes params object in the query parameters', () => {
      expect(contentLink.query.prevParams).toEqual(encodeURI(JSON.stringify(params)));
    });

    it('encodes query object in the query parameters', () => {
      expect(contentLink.query.prevQuery).toEqual(encodeURI(JSON.stringify(query)));
    });

    it('encodes name in the query parameters', () => {
      expect(contentLink.query.prevName).toEqual(name);
    });
  });
});

describe('genContentLinkKeepCurrentBackLink', () => {
  const topicLink = genContentLinkKeepCurrentBackLink(19, false);
  const contentLink = genContentLinkKeepCurrentBackLink(88, true);

  describe('generating for a topic (isLeaf != true)', () => {
    it('returns a valid link object', () => {
      expect(validateLinkObject(topicLink)).toBeTruthy();
    });

    it('returns an object with name pointing to PageName.TOPICS_TOPIC', () => {
      expect(topicLink.name).toEqual(PageNames.TOPICS_TOPIC);
    });

    it('returns a params object with the passed id', () => {
      expect(topicLink.params.id).toEqual(19);
    });

    it('encodes params object in the query parameters', () => {
      expect(topicLink.query.prevParams).toEqual(query.prevParams);
    });

    it('encodes query object in the query parameters', () => {
      expect(topicLink.query.prevQuery).toEqual(query.prevQuery);
    });

    it('encodes name in the query parameters', () => {
      expect(topicLink.query.prevName).toEqual(query.prevName);
    });
  });

  describe('generating for a topic (isLeaf == true)', () => {
    it('returns a valid link object', () => {
      expect(validateLinkObject(contentLink)).toBeTruthy();
    });

    it('returns an object with name pointing to PageName.TOPICS_CONTENT', () => {
      expect(contentLink.name).toEqual(PageNames.TOPICS_CONTENT);
    });

    it('returns a params object with the passed id', () => {
      expect(contentLink.params.id).toEqual(88);
    });

    it('encodes params object in the query parameters', () => {
      expect(contentLink.query.prevParams).toEqual(query.prevParams);
    });

    it('encodes query object in the query parameters', () => {
      expect(contentLink.query.prevQuery).toEqual(query.prevQuery);
    });

    it('encodes name in the query parameters', () => {
      expect(contentLink.query.prevName).toEqual(query.prevName);
    });
  });
});

describe('base_languages on generated links', () => {
  function linksFrom(routeQuery) {
    useRoute.mockReturnValue({ name: PageNames.LIBRARY, params: {}, query: routeQuery });
    const {
      genContentLinkBackLinkCurrentPage,
      genContentLinkKeepCurrentBackLink,
      genContentLinkKeepPreviousBackLink,
      genLibraryPageBackLink,
      genExploreLibrariesPageBackLink,
    } = useContentLink();
    return {
      topic: genContentLinkBackLinkCurrentPage('topic', false),
      resource: genContentLinkBackLinkCurrentPage('resource', true),
      keepCurrent: genContentLinkKeepCurrentBackLink('resource', true),
      keepPrevious: genContentLinkKeepPreviousBackLink('topic'),
      library: genLibraryPageBackLink('device'),
      exploreLibraries: genExploreLibrariesPageBackLink(),
    };
  }

  it("carries the route's value", () => {
    for (const link of Object.values(linksFrom({ base_languages: 'fr' }))) {
      expect(link.query.base_languages).toEqual('fr');
    }
  });

  it("carries the route's all-languages value", () => {
    for (const link of Object.values(linksFrom({ base_languages: '' }))) {
      expect(link.query.base_languages).toEqual('');
    }
  });

  it('carries the stored value when the route has none', () => {
    for (const link of Object.values(linksFrom({}))) {
      expect(link.query.base_languages).toEqual('es');
    }
  });

  it("carries the route's value on an external content URL", () => {
    useRoute.mockReturnValue({
      name: PageNames.LIBRARY,
      params: {},
      query: { base_languages: 'fr' },
    });
    const url = useContentLink().genExternalContentURLBackLinkCurrentPage('resource');
    const search = new URLSearchParams(url.split('?')[1]);
    expect(search.get('base_languages')).toEqual('fr');
  });

  it('returns to a library route with the current value, not the one it left', () => {
    useRoute.mockReturnValue({
      name: PageNames.TOPICS_CONTENT,
      params: { id: 'resource' },
      query: {
        base_languages: 'fr',
        prevName: PageNames.TOPICS_TOPIC,
        prevParams: encodeURI(JSON.stringify({ id: 'topic' })),
        prevQuery: encodeURI(JSON.stringify({ base_languages: 'es', keywords: 'cat' })),
      },
    });
    expect(useContentLink().back.value).toEqual({
      name: PageNames.TOPICS_TOPIC,
      params: { id: 'topic' },
      query: { base_languages: 'fr', keywords: 'cat' },
    });
  });

  it('returns to a page outside the library without adding the value', () => {
    useRoute.mockReturnValue({
      name: PageNames.TOPICS_CONTENT,
      params: { id: 'resource' },
      query: { base_languages: 'fr', prevName: PageNames.BOOKMARKS },
    });
    expect(useContentLink().back.value.query).toEqual({});
  });
});
