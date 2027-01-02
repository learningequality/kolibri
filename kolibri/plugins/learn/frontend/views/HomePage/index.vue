<template>

  <div>
    <transition name="delay-entry">
      <PostSetupModalGroup
        v-if="welcomeModalVisible && isLearner && !picturePasswordPending"
        isOnMyOwnUser
        @cancel="hideWelcomeModal"
      />
    </transition>
    <LearnAppBarPage
      :appBarTitle="learnString('learnLabel')"
      :loading="pageLoading"
    >
      <div
        v-if="!pageLoading"
        role="main"
      >
        <ResourceSyncingUiAlert
          v-if="missingResources"
          @syncComplete="hydrateHomePage"
        />
        <YourClasses
          v-if="displayClasses"
          class="section"
          :classes="classes"
          data-testid="classes"
          short
        />
        <ContinueLearning
          v-if="continueLearning"
          class="section"
          :fromClasses="continueLearningFromClasses"
          :data-testid="
            continueLearningFromClasses
              ? 'continueLearningFromClasses'
              : 'continueLearningOnYourOwn'
          "
        />
        <AssignedCoursesCards
          v-if="hasActiveClassesCourses"
          class="section"
          :courses="activeClassesCourses"
          displayClassName
          recent
          data-testid="recentCourses"
        />
        <AssignedLessonsCards
          v-if="hasActiveClassesLessons"
          class="section"
          :lessons="activeClassesLessons"
          displayClassName
          recent
          data-testid="recentLessons"
        />
        <AssignedQuizzesCards
          v-if="hasActiveClassesQuizzes"
          class="section"
          :quizzes="activeClassesQuizzes"
          displayClassName
          recent
          data-testid="recentQuizzes"
        />
        <ExploreChannels
          v-if="displayExploreChannels"
          :channels="channels"
          :showAllLanguages="showAllLanguages"
          class="section"
          data-testid="exploreChannels"
          :short="
            Boolean(
              displayClasses ||
                hasActiveClassesCourses ||
                continueLearning ||
                hasActiveClassesLessons ||
                hasActiveClassesQuizzes,
            )
          "
        />
      </div>
    </LearnAppBarPage>
  </div>

</template>


<script>

  import { computed, onBeforeUnmount, ref } from 'vue';
  import { useRouter } from 'vue-router/composables';
  import { get, set, useSessionStorage } from '@vueuse/core';
  import client from 'kolibri/client';
  import urls from 'kolibri/urls';
  import useUser from 'kolibri/composables/useUser';
  import usePageTitle, { focusPageHeading } from 'kolibri/composables/usePageTitle';
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
  import { handleApiError } from 'kolibri/utils/appError';
  import useChannels from 'kolibri-common/composables/useChannels';
  import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
  import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
  import { mapState } from 'vuex';
  import { pageLoading } from 'kolibri-common/composables/usePageLoading';
  import { PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING } from 'kolibri-common/constants/Auth';
  import ResourceSyncingUiAlert from '../ResourceSyncingUiAlert';
  import useDeviceSettings from '../../composables/useDeviceSettings';
  import useLanguageFilter from '../../composables/useLanguageFilter';
  import useLearnerResources, {
    setClasses,
    setResumableContentNodes,
  } from '../../composables/useLearnerResources';
  import { setContentNodeProgress } from '../../composables/useContentNodeProgress';
  import { inClasses } from '../../composables/useCoreLearn';
  import { PageNames } from '../../constants';
  import store from '../../store';
  import AssignedCoursesCards from '../classes/AssignedCoursesCards';
  import AssignedLessonsCards from '../classes/AssignedLessonsCards';
  import AssignedQuizzesCards from '../classes/AssignedQuizzesCards';
  import YourClasses from '../YourClasses';
  import LearnAppBarPage from '../LearnAppBarPage';
  import PostSetupModalGroup from '../../../../device/frontend/views/PostSetupModalGroup.vue';
  import commonLearnStrings from '../commonLearnStrings';
  import ContinueLearning from './ContinueLearning';
  import ExploreChannels from './ExploreChannels';

  /**
   * Home page contains useful suggestions for a learner, such as their
   * resources and quizzes in progress, classes, resources to explore, etc.
   * What sections are displayed depends on whether a learner
   * is signed in and also if they're a member of classes.
   */
  const welcomeDismissalKey = 'DEVICE_WELCOME_MODAL_DISMISSED';
  export default {
    name: 'HomePage',
    components: {
      AssignedCoursesCards,
      AssignedLessonsCards,
      AssignedQuizzesCards,
      YourClasses,
      ContinueLearning,
      ExploreChannels,
      LearnAppBarPage,
      ResourceSyncingUiAlert,
      PostSetupModalGroup,
    },
    mixins: [commonLearnStrings],
    setup() {
      usePageTitle(coreStrings.homeLabel$);
      const router = useRouter();
      const { isUserLoggedIn, currentUserId, isLearner, hasRole } = useUser();
      const picturePasswordPending = useSessionStorage(
        PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING,
        false,
      );
      const { canAccessUnassignedContent } = useDeviceSettings();
      const { fetchChannels } = useChannels();
      const { languagePreference } = useLanguagePreference();
      const { setLanguagePreference } = useLanguageFilter();
      const channels = ref([]);
      const isLanguageFilterEmpty = ref(false);
      const {
        classes,
        activeClassesCourses,
        activeClassesLessons,
        activeClassesQuizzes,
        resumableClassesQuizzes,
        resumableClassesResources,
        resumableContentNodes,
        learnerFinishedAllClasses,
      } = useLearnerResources();

      const continueLearningFromClasses = computed(
        () =>
          (get(isUserLoggedIn) && get(resumableClassesQuizzes).length > 0) ||
          get(resumableClassesResources).length > 0,
      );
      const continueLearningOnYourOwn = computed(
        () =>
          get(isUserLoggedIn) &&
          get(learnerFinishedAllClasses) &&
          get(canAccessUnassignedContent) &&
          get(resumableContentNodes).length > 0,
      );

      const continueLearning = computed(
        () => get(continueLearningFromClasses) || get(continueLearningOnYourOwn),
      );

      const hasActiveClassesCourses = computed(
        () =>
          get(isUserLoggedIn) && get(activeClassesCourses) && get(activeClassesCourses).length > 0,
      );
      const hasActiveClassesLessons = computed(
        () =>
          get(isUserLoggedIn) && get(activeClassesLessons) && get(activeClassesLessons).length > 0,
      );
      const hasActiveClassesQuizzes = computed(
        () =>
          get(isUserLoggedIn) && get(activeClassesQuizzes) && get(activeClassesQuizzes).length > 0,
      );
      const displayExploreChannels = computed(() => {
        return (
          (get(channels).length > 0 || get(isLanguageFilterEmpty)) &&
          (!get(isUserLoggedIn) ||
            (get(learnerFinishedAllClasses) && get(canAccessUnassignedContent)))
        );
      });

      const displayClasses = computed(() => {
        return get(isUserLoggedIn) && (get(classes).length || !get(canAccessUnassignedContent));
      });

      const missingResources = computed(() => {
        return (
          get(activeClassesLessons).some(l => l.missing_resource) ||
          get(activeClassesQuizzes).some(q => q.missing_resource)
        );
      });

      function languageParams() {
        const base_languages = get(languagePreference);
        return base_languages ? { base_languages } : {};
      }

      function hydrateHomePage() {
        return client({
          url: urls['kolibri:kolibri.plugins.learn:homehydrate'](),
          params: languageParams(),
        }).then(response => {
          setClasses(response.data.classrooms);
          // Update our hydrated class membership boolean in case it has changed
          // since the learn page was opened.
          set(inClasses, Boolean(response.data.classrooms.length));
          const resumableResults = response.data.resumable_resources.results || [];
          setResumableContentNodes(
            resumableResults,
            response.data.resumable_resources.more || null,
          );
          ContentNodeResource.cacheData(resumableResults);
          for (const progress of response.data.resumable_resources_progress) {
            setContentNodeProgress(progress);
          }
        });
      }

      async function loadChannels() {
        const include_coach_content = get(hasRole);
        const preferred = await fetchChannels({ include_coach_content, ...languageParams() });
        const inAnyLanguage =
          preferred.length || !get(languagePreference)
            ? preferred
            : await fetchChannels({ include_coach_content });
        set(channels, preferred);
        set(isLanguageFilterEmpty, !preferred.length && inAnyLanguage.length > 0);
      }

      let unmounted = false;
      onBeforeUnmount(() => {
        unmounted = true;
      });

      function loadHomePage() {
        return loadChannels()
          .then(() => {
            if (unmounted) {
              return;
            }
            // Library has no link to the class list, so an enrolled learner has to stay on Home.
            if (!get(channels).length && !get(isLanguageFilterEmpty) && !get(inClasses)) {
              router.replace({ name: PageNames.LIBRARY });
              return;
            }

            // force fetch classes and resumable content nodes to make sure that the home
            // page is up-to-date when navigating to other 'Learn' pages and then back
            // to the home page
            return hydrateHomePage().then(() => {
              if (!unmounted) {
                store.commit('SET_PAGE_NAME', PageNames.HOME);
                pageLoading.value = false;
              }
            });
          })
          .catch(error => {
            if (!unmounted) {
              pageLoading.value = false;
              handleApiError({ error, reloadOnReconnect: true, shouldThrow: false });
            }
          });
      }

      function showAllLanguages() {
        setLanguagePreference('');
        focusPageHeading();
        pageLoading.value = true;
        loadHomePage();
      }

      loadHomePage();

      return {
        channels,
        showAllLanguages,
        classes,
        activeClassesCourses,
        activeClassesLessons,
        activeClassesQuizzes,
        hasActiveClassesCourses,
        hasActiveClassesLessons,
        hasActiveClassesQuizzes,
        continueLearningFromClasses,
        continueLearning,
        displayExploreChannels,
        displayClasses,
        missingResources,
        hydrateHomePage,
        pageLoading,
        picturePasswordPending,
        userId: currentUserId,
        isLearner,
      };
    },
    computed: {
      ...mapState({
        welcomeModalVisibleState: 'welcomeModalVisible',
      }),
      welcomeModalVisible() {
        return (
          this.welcomeModalVisibleState &&
          window.localStorage.getItem(`${welcomeDismissalKey}-${this.userId}`) !== 'true'
        );
      },
    },
    created() {
      const welcomeDismissalKey = 'DEVICE_WELCOME_MODAL_DISMISSED';
      if (window.sessionStorage.getItem(`${welcomeDismissalKey}-${this.userId}`) !== 'true') {
        this.$store.commit('SET_WELCOME_MODAL_VISIBLE', true);
      }
    },
    methods: {
      hideWelcomeModal() {
        window.localStorage.setItem(`${welcomeDismissalKey}-${this.userId}`, true);
        this.$store.commit('SET_WELCOME_MODAL_VISIBLE', false);
      },
    },
  };

</script>


<style lang="scss" scoped>

  .section:not(:first-child) {
    margin-top: 32px;
  }

  .section:first-child {
    margin-top: 16px;
  }

</style>
