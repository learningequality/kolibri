<template>

  <CoachImmersivePage
    :loading="pageLoading"
    :appBarTitle="title"
    icon="back"
    :primary="false"
    :route="toolbarRoute"
  >
    <KPageContainer :topMargin="0">
      <MultiPaneLayout ref="multiPaneLayout">
        <template #header>
          <div>
            <h1 class="item-detail-section title">
              <ContentIcon
                v-if="exam"
                class="item-detail-icons"
                :kind="ContentNodeKinds.EXAM"
                :showTooltip="false"
              />
              <LearningActivityIcon
                v-else
                class="item-detail-icons"
                :kind="exercise.learning_activities || []"
              />
              {{ title }}
              <CoachContentLabel
                class="item-detail-icons"
                :value="exercise.num_coach_contents || 0"
                :isTopic="false"
              />
            </h1>
          </div>
        </template>

        <template
          v-if="learners.length > 0"
          #aside
        >
          <QuestionDetailLearnerList
            :learners="learners"
            :selectedLearnerNumber="learnerIndex"
            @select="navigateToNewAttempt($event)"
          />
        </template>
        <template
          v-if="learners.length > 0"
          #main
        >
          <div
            class="exercise-section"
            :style="{ backgroundColor: 'var(--tokens-surface)' }"
          >
            <KCheckbox
              :label="coreString('showCorrectAnswerLabel')"
              :checked="showCorrectAnswer"
              @change="toggleShowCorrectAnswer"
            />
            <InteractionList
              v-if="!showCorrectAnswer"
              :interactions="currentInteractionHistory"
              :selectedInteractionIndex="interactionIndex"
              @select="navigateToNewInteraction($event)"
            />
            <ContentViewer
              v-if="currentInteraction"
              :contentNode="exercise"
              :itemId="currentLearner.item"
              :allowHints="false"
              :answerState="answerState"
              :showCorrectAnswer="showCorrectAnswer"
              :interactive="false"
            />
          </div>
        </template>
      </MultiPaneLayout>
    </KPageContainer>
  </CoachImmersivePage>

</template>


<script>

  import { mapGetters, mapState } from 'vuex';
  import { ContentNodeKinds } from 'kolibri/constants';
  import usePageTitle from 'kolibri/composables/usePageTitle';
  import InteractionList from 'kolibri-common/components/quizzes/InteractionList';
  import MultiPaneLayout from 'kolibri-common/components/MultiPaneLayout';
  import CoachContentLabel from 'kolibri-common/components/labels/CoachContentLabel';
  import LearningActivityIcon from 'kolibri-common/components/ResourceDisplayAndSearch/LearningActivityIcon.vue';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import { pageLoading } from 'kolibri-common/composables/usePageLoading';
  import commonCoach from '../../common';
  import CoachImmersivePage from '../../CoachImmersivePage';
  import QuestionDetailLearnerList from '../QuestionDetailLearnerList';
  import { PageNames } from '../../../constants';
  import store from '../../../store';

  export default {
    name: 'QuestionLearnersReport',
    components: {
      QuestionDetailLearnerList,
      InteractionList,
      MultiPaneLayout,
      CoachContentLabel,
      CoachImmersivePage,
      LearningActivityIcon,
    },
    mixins: [commonCoach, commonCoreStrings],
    setup() {
      usePageTitle(() => store.state.questionDetail.title, { hasVisibleHeading: true });
      return { pageLoading, ContentNodeKinds };
    },
    data() {
      return {
        prevRoute: null,
        showCorrectAnswer: false,
      };
    },
    computed: {
      ...mapState('questionDetail', [
        'exam',
        'exercise',
        'interactionIndex',
        'learnerId',
        'questionId',
        'title',
      ]),
      ...mapGetters('questionDetail', [
        'currentLearner',
        'currentInteraction',
        'currentInteractionHistory',
        'learners',
        'learnerIndex',
      ]),
      // Do not pass in answerState if showCorrectAnswer is set to true
      // answerState has a precedence over showCorrectAnswer
      answerState() {
        if (
          !this.showCorrectAnswer &&
          this.currentInteraction &&
          this.currentInteraction.type === 'answer'
        ) {
          return this.currentInteraction.answer;
        }
        return null;
      },
      toolbarRoute() {
        return (
          this.prevRoute ||
          this.classRoute(PageNames.EXAM_SUMMARY, { tabId: 'tabDifficultQuestions' })
        );
      },
    },
    beforeRouteEnter(to, from, next) {
      next(vm => {
        vm.prevRoute = from;
      });
    },
    methods: {
      navigateToNewAttempt(learnerIndex) {
        this.showCorrectAnswer = false;
        const learnerId = this.learners[learnerIndex].id;
        this.navigate({
          questionId: this.questionId,
          learnerId,
          interactionIndex: 0,
        });
        this.$refs.multiPaneLayout.scrollMainToTop();
      },
      navigateToNewInteraction(interactionIndex) {
        this.navigate({
          questionId: this.questionId,
          learnerId: this.learnerId,
          interactionIndex,
        });
      },
      navigate(params) {
        this.$router.push({
          name: this.name,
          params: {
            classId: this.$route.params.classId,
            quizId: this.$route.params.quizId,
            lessonId: this.$route.params.lessonId,
            groupId: this.$route.params.groupId,
            ...params,
          },
        });
      },
      toggleShowCorrectAnswer() {
        this.showCorrectAnswer = !this.showCorrectAnswer;
        this.$forceUpdate();
      },
    },
  };

</script>


<style lang="scss" scoped>

  .exercise-section {
    padding: 16px;

    h3 {
      margin-top: 0;
    }
  }

  .title {
    margin-bottom: 0;
  }

  .item-detail-section {
    display: inline-block;
    margin-top: 0;
  }

  .item-detail-icons {
    position: relative;
    top: -2px;
  }

</style>
