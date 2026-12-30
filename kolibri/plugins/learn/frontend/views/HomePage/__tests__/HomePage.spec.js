import { render, screen, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import flushPromises from 'flush-promises';
import { set } from '@vueuse/core';
import client from 'kolibri/client';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';

import { useDevicesWithFilter } from 'kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/useDevices';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import useTotalProgress, { useTotalProgressMock } from 'kolibri/composables/useTotalProgress'; // eslint-disable-line
import { ref } from 'vue';
// eslint-disable-next-line import-x/named
import useChannels, { useChannelsMock } from 'kolibri-common/composables/useChannels';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import { handleApiError } from 'kolibri/utils/appError';
import pending from '../../../__tests__/utils/pending';
import { inClasses } from '../../../composables/useCoreLearn';
import { ClassesPageNames, PageNames } from '../../../constants';
import store from '../../../store';
import AssignedLessonsCards from '../../classes/AssignedLessonsCards';
import AssignedQuizzesCards from '../../classes/AssignedQuizzesCards';
import YourClasses from '../../YourClasses';
import ContinueLearning from '../ContinueLearning';
import ExploreChannels from '../ExploreChannels';
import { languageFilterEmptyMessageStrings } from '../../LanguageFilterEmptyMessage';
import HomePage from '../index';
/* eslint-disable import-x/named */
import useDeviceSettings, { useDeviceSettingsMock } from '../../../composables/useDeviceSettings';
import useLearnerResources, {
  useLearnerResourcesMock,
} from '../../../composables/useLearnerResources';
/* eslint-enable import-x/named */
jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/utils/appError');
jest.mock('kolibri-common/components/syncComponentSet/SelectDeviceModalGroup/useDevices');
jest.mock('kolibri-common/composables/useChannels');
jest.mock('kolibri/composables/useUser');
jest.mock('../../../composables/useDeviceSettings');
jest.mock('../../../composables/useLearnerResources');
jest.mock('../../../composables/useContentLink');
jest.mock('kolibri-common/composables/usePageLoading');
// Needed to test anything where children use this composable
jest.mock('kolibri-common/composables/useLearningActivities');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('kolibri/composables/useTotalProgress');

const { yourClassesHeader$ } = createTranslator(YourClasses.name, YourClasses.$trs);
const { continueLearningFromClassesHeader$, continueLearningOnYourOwnHeader$ } = createTranslator(
  ContinueLearning.name,
  ContinueLearning.$trs,
);
const { recentLessonsHeader$ } = createTranslator(
  AssignedLessonsCards.name,
  AssignedLessonsCards.$trs,
);
const { recentQuizzesHeader$ } = createTranslator(
  AssignedQuizzesCards.name,
  AssignedQuizzesCards.$trs,
);
const { header$: exploreChannelsHeader$ } = createTranslator(
  ExploreChannels.name,
  ExploreChannels.$trs,
);

function renderPage({ query } = {}) {
  const router = new VueRouter({
    mode: 'abstract',
    routes: [
      {
        name: PageNames.HOME,
        path: '/',
      },
      {
        name: ClassesPageNames.CLASS_ASSIGNMENTS,
        path: '/class',
      },
      {
        name: ClassesPageNames.ALL_CLASSES,
        path: '/classes',
      },
      {
        name: PageNames.LIBRARY,
        path: '/library',
      },
      {
        name: PageNames.TOPICS_TOPIC,
        path: '/topics/',
      },
    ],
  });
  router.push({ name: PageNames.HOME, query });

  const { unmount } = render(HomePage, {
    routes: router,
    store: {
      state: { core: {}, welcomeModalVisible: false },
      mutations: {
        SET_WELCOME_MODAL_VISIBLE: jest.fn(),
      },
    },
  });
  return { router, unmount };
}

function querySectionHeading(name) {
  return screen.queryByRole('heading', { name });
}

describe(`HomePage`, () => {
  beforeAll(() => {
    useKResponsiveWindow.mockImplementation(() => ({
      windowIsSmall: false,
    }));
  });

  let totalProgressMock;
  beforeEach(() => {
    jest.clearAllMocks();
    // set back to default values defined in __mocks__
    useUser.mockImplementation(() => useUserMock());
    useDeviceSettings.mockImplementation(() => useDeviceSettingsMock());
    useLearnerResources.mockImplementation(() => useLearnerResourcesMock());
    useDevicesWithFilter.mockReturnValue({
      devices: [
        {
          id: '1',
          available: true,
        },
      ],
    });
    useChannels.mockImplementation(() =>
      useChannelsMock({
        fetchChannels: jest.fn(() => Promise.resolve([{ id: 'channel-1', name: 'Channel 1' }])),
      }),
    );
    totalProgressMock = { totalProgress: ref(null) };
    useTotalProgress.mockImplementation(() => useTotalProgressMock(totalProgressMock));
  });

  it(`smoke test`, () => {
    renderPage();
    expect(screen.getByRole('main')).toBeInTheDocument();
  });

  it(`renders a single hidden "Home" h1`, () => {
    renderPage();
    const headings = screen.getAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(coreStrings.homeLabel$());
    expect(headings[0]).toHaveClass('visuallyhidden');
  });

  describe(`"Your classes" section`, () => {
    it(`the section is not displayed for a guest user`, () => {
      renderPage();
      expect(querySectionHeading(yourClassesHeader$())).not.toBeInTheDocument();
    });

    it(`the section is not displayed for a signed in user who has no classes and can access unassigned content`, () => {
      useDeviceSettings.mockImplementation(() =>
        useDeviceSettingsMock({ canAccessUnassignedContent: true }),
      );
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      renderPage();
      expect(querySectionHeading(yourClassesHeader$())).not.toBeInTheDocument();
    });

    it(`the section is displayed for a signed in user with no classes who cannot access unassigned content`, () => {
      useDeviceSettings.mockImplementation(() =>
        useDeviceSettingsMock({ canAccessUnassignedContent: false }),
      );
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      renderPage();
      expect(querySectionHeading(yourClassesHeader$())).toBeInTheDocument();
    });

    it(`classes are displayed for a signed in user who is enrolled in some classes`, () => {
      const CLASSES = [
        { id: 'class-1', name: 'Class 1' },
        { id: 'class-2', name: 'Class 2' },
      ];
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      useLearnerResources.mockImplementation(() => useLearnerResourcesMock({ classes: CLASSES }));
      renderPage();
      const links = within(screen.getByTestId('classes')).getAllByTestId('classLink');
      expect(links).toHaveLength(CLASSES.length);
      CLASSES.forEach((c, idx) => {
        expect(links[idx]).toHaveAccessibleName(c.name);
      });
    });
  });

  describe(`"Continue learning from classes" section`, () => {
    it(`the section is not displayed for a guest user`, () => {
      renderPage();
      expect(querySectionHeading(continueLearningFromClassesHeader$())).not.toBeInTheDocument();
    });

    it(`the section is not displayed for a signed in user who has
      no classes resources or quizzes in progress`, () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      renderPage();
      expect(querySectionHeading(continueLearningFromClassesHeader$())).not.toBeInTheDocument();
    });

    describe(`for a signed in user who has some resources or quizzes in progress`, () => {
      const CLASS_QUIZ_PATH = '/class-quiz';
      const CLASS_QUIZZES = [
        { id: 'class-quiz-1', title: 'Class quiz 1' },
        { id: 'class-quiz-2', title: 'Class quiz 2' },
      ];
      const CLASS_RESOURCES = [
        {
          contentNodeId: 'class-resource-1',
          lessonId: 'class-1-lesson',
          classId: 'class-1',
          progress: 0.5,
          contentNode: { id: 'class-resource-1', title: 'Class resource 1', is_leaf: true },
        },
        {
          contentNodeId: 'class-resource-2',
          lessonId: 'class-2-lesson',
          classId: 'class-2',
          progress: 0.5,
          contentNode: { id: 'class-resource-2', title: 'Class resource 2', is_leaf: true },
        },
      ];

      beforeEach(() => {
        useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
        useLearnerResources.mockImplementation(() =>
          useLearnerResourcesMock({
            resumableClassesQuizzes: CLASS_QUIZZES,
            resumableClassesResources: CLASS_RESOURCES,
            getClassQuizLink() {
              return { path: CLASS_QUIZ_PATH };
            },
          }),
        );
      });

      it(`the section is displayed and contains classes resources and quizzes in progress`, async () => {
        renderPage();
        expect(querySectionHeading(continueLearningFromClassesHeader$())).toBeInTheDocument();
        const section = within(screen.getByTestId('continueLearningFromClasses'));
        for (const resource of CLASS_RESOURCES) {
          expect(
            await section.findByRole('link', { name: resource.contentNode.title }),
          ).toBeVisible();
        }
        for (const quiz of CLASS_QUIZZES) {
          expect(await section.findByRole('link', { name: quiz.title })).toBeVisible();
        }
      });

      it(`the "Continue learning on your own" section is not displayed
        even when the user also has non-classes resources in progress`, () => {
        useDeviceSettings.mockImplementation(() =>
          useDeviceSettingsMock({ canAccessUnassignedContent: true }),
        );
        useLearnerResources.mockImplementation(() =>
          useLearnerResourcesMock({
            resumableClassesQuizzes: CLASS_QUIZZES,
            resumableClassesResources: CLASS_RESOURCES,
            learnerFinishedAllClasses: true,
            resumableContentNodes: [
              { id: 'non-class-resource-1', title: 'Non-class resource 1', is_leaf: true },
            ],
          }),
        );
        renderPage();
        expect(querySectionHeading(continueLearningFromClassesHeader$())).toBeInTheDocument();
        expect(querySectionHeading(continueLearningOnYourOwnHeader$())).not.toBeInTheDocument();
      });

      it(`quizzes in progress link to their class quiz`, async () => {
        renderPage();
        const section = within(screen.getByTestId('continueLearningFromClasses'));
        for (const quiz of CLASS_QUIZZES) {
          expect(await section.findByRole('link', { name: quiz.title })).toHaveAttribute(
            'href',
            CLASS_QUIZ_PATH,
          );
        }
      });
    });
  });

  describe(`"Recent lessons" section`, () => {
    it(`the section is not displayed for a guest user`, () => {
      renderPage();
      expect(querySectionHeading(recentLessonsHeader$())).not.toBeInTheDocument();
    });

    it(`the section is not displayed for a signed in user
      who has no active lessons`, () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      renderPage();
      expect(querySectionHeading(recentLessonsHeader$())).not.toBeInTheDocument();
    });

    it(`active lessons are displayed for a signed in user who has some`, async () => {
      const LESSONS = [
        { id: 'lesson-1', title: 'Lesson 1', active: true },
        { id: 'lesson-2', title: 'Lesson 2', active: true },
      ];
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      useLearnerResources.mockImplementation(() =>
        useLearnerResourcesMock({
          activeClassesLessons: ref(LESSONS),
          getClassLessonLink() {
            return { path: '/class-lesson' };
          },
        }),
      );
      renderPage();
      expect(querySectionHeading(recentLessonsHeader$())).toBeInTheDocument();
      const section = within(screen.getByTestId('recentLessons'));
      for (const lesson of LESSONS) {
        expect(await section.findByRole('link', { name: lesson.title })).toBeVisible();
      }
    });
  });

  describe(`"Recent quizzes" section`, () => {
    it(`the section is not displayed for a guest user`, () => {
      renderPage();
      expect(querySectionHeading(recentQuizzesHeader$())).not.toBeInTheDocument();
    });

    it(`the section is not displayed for a signed in user
      who has no active quizzes`, () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      renderPage();
      expect(querySectionHeading(recentQuizzesHeader$())).not.toBeInTheDocument();
    });

    it(`active quizzes are displayed for a signed in user who has some`, async () => {
      const QUIZZES = [
        { id: 'quiz-1', title: 'Quiz 1', active: true },
        { id: 'quiz-2', title: 'Quiz 2', active: true },
      ];
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      useLearnerResources.mockImplementation(() =>
        useLearnerResourcesMock({
          activeClassesQuizzes: ref(QUIZZES),
          getClassQuizLink() {
            return { path: '/class-quiz' };
          },
        }),
      );
      renderPage();
      expect(querySectionHeading(recentQuizzesHeader$())).toBeInTheDocument();
      const section = within(screen.getByTestId('recentQuizzes'));
      for (const quiz of QUIZZES) {
        expect(await section.findByRole('link', { name: quiz.title })).toBeVisible();
      }
    });
  });

  describe(`"Continue learning on your own" section`, () => {
    it(`the section is not displayed for a guest user`, () => {
      renderPage();
      expect(querySectionHeading(continueLearningOnYourOwnHeader$())).not.toBeInTheDocument();
    });

    it(`the section is not displayed for a signed in user
      who hasn't finished all their classes resources and quizzes yet`, () => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      renderPage();
      expect(querySectionHeading(continueLearningOnYourOwnHeader$())).not.toBeInTheDocument();
    });

    describe(`for a signed in user
      who has finished all their classes resources and quizzes
      and has some non-classes resources in progress`, () => {
      const NON_CLASS_RESOURCES = [
        { id: 'non-class-resource-1', title: 'Non-class resource 1', is_leaf: true },
        { id: 'non-class-resource-2', title: 'Non-class resource 2', is_leaf: true },
      ];

      beforeEach(() => {
        useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
        useLearnerResources.mockImplementation(() =>
          useLearnerResourcesMock({
            learnerFinishedAllClasses: true,
            resumableContentNodes: NON_CLASS_RESOURCES,
          }),
        );
      });

      it(`the section is not displayed when access to unassigned content is not allowed`, () => {
        renderPage();
        expect(querySectionHeading(continueLearningOnYourOwnHeader$())).not.toBeInTheDocument();
      });

      describe(`when access to unassigned content is allowed`, () => {
        beforeEach(() => {
          useDeviceSettings.mockImplementation(() =>
            useDeviceSettingsMock({
              canAccessUnassignedContent: true,
            }),
          );
        });

        it(`the section is displayed and contains non-classes resources in progress`, async () => {
          renderPage();
          expect(querySectionHeading(continueLearningOnYourOwnHeader$())).toBeInTheDocument();
          const section = within(screen.getByTestId('continueLearningOnYourOwn'));
          for (const resource of NON_CLASS_RESOURCES) {
            expect(await section.findByRole('link', { name: resource.title })).toBeVisible();
          }
        });
      });
    });
  });

  describe(`"Explore channels" section`, () => {
    it(`the section is not displayed when there are no channels available`, async () => {
      useChannels.mockImplementation(() => useChannelsMock());
      renderPage();
      await flushPromises();
      expect(querySectionHeading(exploreChannelsHeader$())).not.toBeInTheDocument();
    });

    describe(`when there are some channels available`, () => {
      beforeEach(() => {
        const channels = [{ id: 'channel-1' }];
        useChannels.mockImplementation(() =>
          useChannelsMock({
            fetchChannels: jest.fn(() => Promise.resolve(channels)),
          }),
        );
      });

      it(`the section is not displayed for a signed in user
        who hasn't finished all their classes resources and quizzes yet`, async () => {
        useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
        renderPage();
        await flushPromises();
        expect(querySectionHeading(exploreChannelsHeader$())).not.toBeInTheDocument();
      });

      it(`the section is not displayed for a signed in user
        who has finished all their classes resources and quizzes
        when access to unassigned content is not allowed`, async () => {
        useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
        useLearnerResources.mockImplementation(() =>
          useLearnerResourcesMock({
            learnerFinishedAllClasses: true,
          }),
        );
        renderPage();
        await flushPromises();
        expect(querySectionHeading(exploreChannelsHeader$())).not.toBeInTheDocument();
      });

      it(`the section is displayed for a signed in user
        who has finished all their classes resources and quizzes
        when access to unassigned content is allowed`, async () => {
        useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
        useLearnerResources.mockImplementation(() =>
          useLearnerResourcesMock({
            learnerFinishedAllClasses: true,
          }),
        );
        useDeviceSettings.mockImplementation(() =>
          useDeviceSettingsMock({
            canAccessUnassignedContent: true,
          }),
        );
        renderPage();
        await flushPromises();
        expect(querySectionHeading(exploreChannelsHeader$())).toBeInTheDocument();
      });

      it(`the section is displayed for a guest user`, async () => {
        renderPage();
        await flushPromises();
        expect(querySectionHeading(exploreChannelsHeader$())).toBeInTheDocument();
      });
    });
  });

  describe(`with a stored language preference`, () => {
    const SPANISH = { id: 'channel-es', name: 'Canal', root: 'root-es' };
    const ENGLISH = { id: 'channel-en', name: 'Channel', root: 'root-en' };
    let fetchChannels;

    beforeEach(() => {
      client.__setPayload({
        classrooms: [],
        resumable_resources: [],
        resumable_resources_progress: [],
      });
      useUser.mockImplementation(() =>
        useUserMock({ isUserLoggedIn: true, currentUserId: 'user-1' }),
      );
      useLanguagePreference().storeLanguagePreference('es');
      useDeviceSettings.mockImplementation(() =>
        useDeviceSettingsMock({ canAccessUnassignedContent: true }),
      );
      useLearnerResources.mockImplementation(() =>
        useLearnerResourcesMock({ learnerFinishedAllClasses: true }),
      );
      fetchChannels = jest.fn();
      useChannels.mockImplementation(() => useChannelsMock({ fetchChannels }));
    });

    afterEach(() => {
      set(pageLoading, false);
      client.__reset();
    });

    it(`requests channels and resumable resources in that language`, async () => {
      fetchChannels.mockResolvedValue([SPANISH]);
      renderPage();
      await flushPromises();
      expect(fetchChannels.mock.calls).toEqual([
        [{ include_coach_content: false, base_languages: 'es' }],
      ]);
      expect(client).toHaveBeenCalledWith(
        expect.objectContaining({ params: { base_languages: 'es' } }),
      );
      expect(
        within(screen.getByTestId('exploreChannels')).getByRole('link', { name: SPANISH.name }),
      ).toBeVisible();
    });

    it(`stays on Home and offers every language when no channel matches`, async () => {
      fetchChannels.mockImplementation(({ base_languages }) =>
        Promise.resolve(base_languages ? [] : [ENGLISH]),
      );
      const { router } = renderPage();
      await flushPromises();
      expect(router.currentRoute.path).toBe('/');
      const section = within(screen.getByTestId('exploreChannels'));
      expect(section.queryByRole('link', { name: ENGLISH.name })).not.toBeInTheDocument();

      await userEvent.click(
        section.getByRole('button', {
          name: languageFilterEmptyMessageStrings.showAllLanguagesAction$(),
        }),
      );
      await flushPromises();
      expect(
        within(screen.getByTestId('exploreChannels')).getByRole('link', { name: ENGLISH.name }),
      ).toBeVisible();
      expect(client).toHaveBeenLastCalledWith(expect.objectContaining({ params: {} }));
      expect(useLanguagePreference().languagePreference.value).toBe('');
      expect(screen.getByRole('heading', { level: 1 })).toHaveFocus();
    });

    it(`applies the stored preference over a language in the page's address`, async () => {
      fetchChannels.mockImplementation(({ base_languages }) =>
        Promise.resolve(base_languages ? [] : [ENGLISH]),
      );
      const { router } = renderPage({ query: { base_languages: 'sw' } });
      await flushPromises();
      expect(router.currentRoute.query).toEqual({ base_languages: 'sw' });
      expect(fetchChannels.mock.calls[0][0].base_languages).toBe('es');
      expect(client).toHaveBeenLastCalledWith(
        expect.objectContaining({ params: { base_languages: 'es' } }),
      );

      await userEvent.click(
        screen.getByRole('button', {
          name: languageFilterEmptyMessageStrings.showAllLanguagesAction$(),
        }),
      );
      await flushPromises();
      expect(
        within(screen.getByTestId('exploreChannels')).getByRole('link', { name: ENGLISH.name }),
      ).toBeVisible();
      expect(client).toHaveBeenLastCalledWith(expect.objectContaining({ params: {} }));
      expect(router.currentRoute.query).toEqual({ base_languages: '' });
    });
  });

  describe(`when the device has no channels`, () => {
    beforeEach(() => {
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      useChannels.mockImplementation(() =>
        useChannelsMock({ fetchChannels: jest.fn(() => Promise.resolve([])) }),
      );
    });

    afterEach(() => {
      set(inClasses, false);
      client.__reset();
    });

    it(`a learner enrolled in a class stays on the home page and sees the class`, async () => {
      const enrolledClass = { id: 'class-1', name: 'Class 1' };
      set(inClasses, true);
      // Staying on Home means hydrateHomePage() now runs, and a malformed payload
      // would be swallowed by the mocked handleApiError rather than fail the test.
      client.__setPayload({
        classrooms: [enrolledClass],
        resumable_resources: [],
        resumable_resources_progress: [],
      });
      useLearnerResources.mockImplementation(() =>
        useLearnerResourcesMock({ classes: [enrolledClass] }),
      );
      const { router } = renderPage();
      await flushPromises();
      expect(router.currentRoute.path).toBe('/');
      expect(
        within(screen.getByTestId('classes')).getByRole('link', { name: enrolledClass.name }),
      ).toBeVisible();
    });

    it(`a learner with no classes is redirected to the library`, async () => {
      const { router } = renderPage();
      await flushPromises();
      expect(router.currentRoute.name).toBe(PageNames.LIBRARY);
    });
  });

  describe(`when fetching channels fails`, () => {
    afterEach(() => {
      set(pageLoading, false);
    });

    it(`clears the loader and reports the error`, async () => {
      const error = new Error('Channel list failed');
      useUser.mockImplementation(() => useUserMock({ isUserLoggedIn: true }));
      useChannels.mockImplementation(() =>
        useChannelsMock({ fetchChannels: jest.fn(() => Promise.reject(error)) }),
      );
      set(pageLoading, true);
      renderPage();
      expect(screen.queryByRole('main')).not.toBeInTheDocument();
      await flushPromises();
      expect(screen.getByRole('main')).toBeInTheDocument();
      expect(handleApiError).toHaveBeenCalledWith({
        error,
        reloadOnReconnect: true,
        shouldThrow: false,
      });
    });
  });

  describe(`when the page is left while channels are loading`, () => {
    let channels;

    beforeEach(() => {
      channels = pending();
      useChannels.mockImplementation(() =>
        useChannelsMock({ fetchChannels: jest.fn(() => channels.promise) }),
      );
      set(pageLoading, true);
    });

    afterEach(() => {
      set(pageLoading, false);
    });

    it(`does not redirect the next page to the library`, async () => {
      const { router, unmount } = renderPage();
      await router.push({ name: PageNames.TOPICS_TOPIC });
      await flushPromises();
      unmount();
      channels.resolve([]);
      await flushPromises();
      expect(router.currentRoute.name).toBe(PageNames.TOPICS_TOPIC);
      expect(pageLoading.value).toBe(true);
    });

    it(`does not report a failure over the next page`, async () => {
      const { unmount } = renderPage();
      await flushPromises();
      unmount();
      channels.reject(new Error('Channel list failed'));
      await flushPromises();
      expect(handleApiError).not.toHaveBeenCalled();
      expect(pageLoading.value).toBe(true);
    });
  });

  describe(`when the page is left while its class data is loading`, () => {
    let hydration;

    beforeEach(() => {
      hydration = pending();
      client.mockReturnValue(hydration.promise);
      set(pageLoading, true);
    });

    afterEach(() => {
      set(pageLoading, false);
      client.__reset();
    });

    it(`leaves the next page's name and loader alone`, async () => {
      const { unmount } = renderPage();
      await flushPromises();
      expect(client).toHaveBeenCalled();
      store.commit('SET_PAGE_NAME', PageNames.LIBRARY);
      unmount();
      hydration.resolve({
        data: { classrooms: [], resumable_resources: [], resumable_resources_progress: [] },
      });
      await flushPromises();
      expect(handleApiError).not.toHaveBeenCalled();
      expect(store.state.pageName).toBe(PageNames.LIBRARY);
      expect(pageLoading.value).toBe(true);
    });
  });
});
