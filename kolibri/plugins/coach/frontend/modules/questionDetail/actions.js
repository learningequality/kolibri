import get from 'lodash/get';
import Modalities from 'kolibri-constants/Modalities';
import AttemptLogResource from 'kolibri-common/apiResources/AttemptLogResource';

export function setLearners(store, params) {
  const { questionId, exerciseId, quizId, classId, groupId, lessonId } = params;
  const queryParams = {
    item: questionId,
    content: exerciseId,
  };
  if (quizId) {
    queryParams.content = quizId;
  }
  if (classId) {
    queryParams.classroom = classId;
  }
  if (groupId) {
    queryParams.learner_group = groupId;
  }
  const practiceQuiz =
    exerciseId &&
    get(store.rootState.classSummary.contentMap[exerciseId], ['options', 'modality']) ===
      Modalities.QUIZ;
  if (quizId || practiceQuiz) {
    queryParams.latest = true;
  }
  return AttemptLogResource.list(queryParams).then(attemptLogs => {
    let learners;
    // Add learner information to each attemptLog to turn this into
    // a list of learners with attempt information intermixed.
    if (quizId || practiceQuiz) {
      // For quizzes, run through all learners in the appropriate collection
      // So that we can show 'not attempted' in the sidebar for additional
      // info.
      const groupLearnerIds =
        groupId && store.rootGetters['classSummary/getLearnersForGroups']([groupId]);
      if (practiceQuiz) {
        if (groupId) {
          // If for a group just show learners in the group
          learners = groupLearnerIds;
        } else {
          learners = store.rootGetters['classSummary/getLearnersForLesson'](
            store.rootState.classSummary.lessonMap[lessonId],
          );
        }
        learners = learners.map(learner_id => ({ learner_id }));
      } else {
        learners = Object.values(store.rootState.classSummary.examLearnerStatusMap[quizId]);
        if (store.rootState.classSummary.examMap[quizId].active) {
          learners = learners.filter(learner => learner.submitted);
        }
        if (groupId) {
          learners = learners.filter(learner => groupLearnerIds.includes(learner.learner_id));
        }
      }
      learners = learners.map(learner => {
        const returnLearner = {};
        const attemptLog = attemptLogs.find(log => log.user === learner.learner_id);
        if (attemptLog) {
          Object.assign(returnLearner, attemptLog);
        } else {
          Object.assign(returnLearner, {
            item: questionId,
            noattempt: true,
          });
        }
        returnLearner.item = returnLearner.item.split(':')[1] || returnLearner.item;
        Object.assign(returnLearner, store.rootState.classSummary.learnerMap[learner.learner_id]);
        return returnLearner;
      });
    } else {
      // For exercises, only run through the learners with attempts
      learners = attemptLogs.map(attemptLog => {
        const learner = store.rootState.classSummary.learnerMap[attemptLog.user];
        return {
          ...attemptLog,
          ...learner,
        };
      });
    }

    learners = learners.filter(learner => !learner.correct);

    // Re-set the learner data.
    store.commit('SET_LEARNERS', learners);
    return store.getters.learners;
  });
}
