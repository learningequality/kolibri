<template>

  <CoachAppBarPage :loading="pageLoading">
    <KPageContainer>
      <ReportsResourceHeader
        :resource="resource"
        @previewClick="onPreviewClick"
      />

      <ReportsControls @export="exportCSV">
        <p>
          <StatusSummary :tally="tally" />
        </p>
      </ReportsControls>

      <ReportsLearnersTable
        :entries="table"
        :questionCount="
          resource.assessmentmetadata && resource.assessmentmetadata.number_of_assessments
        "
      />
    </KPageContainer>
  </CoachAppBarPage>

</template>


<script>

  import sortBy from 'lodash/sortBy';
  import { mapState } from 'vuex';
  import usePageTitle from 'kolibri/composables/usePageTitle';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import { pageLoading } from 'kolibri-common/composables/usePageLoading';
  import commonCoach from '../../common';
  import CoachAppBarPage from '../../CoachAppBarPage';
  import { PageNames } from '../../../constants';
  import CSVExporter from '../../../csv/exporter';
  import * as csvFields from '../../../csv/fields';
  import ReportsResourceHeader from '../../common/ReportsResourceHeader';
  import ReportsControls from '../../common/ReportsControls';
  import ReportsLearnersTable from '../../common/tables/ReportsLearnersTable';
  import { coachStrings } from '../../common/commonCoachStrings';
  import useClassSummary from '../../../composables/useClassSummary';

  export default {
    name: 'GroupLessonExerciseLearnersPage',
    components: {
      CoachAppBarPage,
      ReportsResourceHeader,
      ReportsControls,
      ReportsLearnersTable,
    },
    mixins: [commonCoach, commonCoreStrings],
    setup() {
      const { className, content, group, lesson } = useClassSummary();
      usePageTitle(
        () => [
          coachStrings.learnersLabel$(),
          content.value?.title,
          lesson.value?.title,
          group.value?.name,
          className.value,
        ],
        { hasVisibleHeading: true },
      );
      return { pageLoading, lesson, group };
    },
    computed: {
      ...mapState('resourceDetail', ['resource']),
      recipients() {
        return this.getLearnersForGroups([this.$route.params.groupId]);
      },
      tally() {
        return this.getContentStatusTally(this.$route.params.exerciseId, this.recipients);
      },
      table() {
        const learners = this.recipients.map(learnerId => this.learnerMap[learnerId]);
        const sorted = sortBy(learners, ['name']);
        return sorted.map(learner => {
          const groups = this.getGroupNamesForLearner(learner.id);
          const tableRow = {
            groups,
            statusObj: this.getContentStatusObjForLearner(
              this.$route.params.exerciseId,
              learner.id,
            ),
            link: this.link(learner.id),
          };

          Object.assign(tableRow, learner);
          return tableRow;
        });
      },
    },
    methods: {
      link(learnerId) {
        return this.classRoute(PageNames.LESSON_EXERCISE_LEARNER_PAGE_ROOT, {
          learnerId,
        });
      },
      exportCSV() {
        const columns = [
          ...csvFields.name(),
          ...csvFields.learnerProgress('statusObj.status'),
          ...csvFields.timeSpent('statusObj.time_spent'),
          ...csvFields.list('groups', 'groupsLabel'),
          ...csvFields.lastActivity('statusObj.last_activity'),
        ];

        const exporter = new CSVExporter(columns, this.className);
        exporter.addNames({
          group: this.group.name,
          lesson: this.lesson.title,
          resource: this.resource.title,
        });

        exporter.export(this.table);
      },
      onPreviewClick() {
        this.$router.push(
          this.$router.getRoute(
            'RESOURCE_CONTENT_PREVIEW',
            {
              contentId: this.resource.id,
            },
            this.defaultBackLinkQuery,
          ),
        );
      },
    },
  };

</script>


<style lang="scss" scoped>

  @import '../../common/print-table';

  .stats {
    margin-right: 16px;
  }

</style>
