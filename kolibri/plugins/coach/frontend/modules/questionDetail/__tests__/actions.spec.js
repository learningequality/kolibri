import { Store } from 'vuex';
import Modalities from 'kolibri-constants/Modalities';
import client from 'kolibri/client';
import { STATUSES } from '../../classSummary/constants';
import classSummary from '../../classSummary';
import questionDetail from '..';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');

const CLASS_ID = 'class-id';
const GROUP_ID = 'group-id';
const IN_GROUP_ID = 'in-group-learner-id';
const OUTSIDE_GROUP_ID = 'outside-group-learner-id';
const EXERCISE_ID = 'exercise-content-id';
const LESSON_ID = 'lesson-id';
const QUESTION_ID = 'question-id';
const QUIZ_ID = 'quiz-id';

function makeStore({
  modality = Modalities.QUIZ,
  active = false,
  lessonAssignments = [CLASS_ID],
  learnerStatuses = {
    [IN_GROUP_ID]: { status: STATUSES.completed, submitted: true },
    [OUTSIDE_GROUP_ID]: { status: STATUSES.completed, submitted: true },
  },
} = {}) {
  const store = new Store({ modules: { classSummary, questionDetail } });
  Object.assign(store.state.classSummary, {
    id: CLASS_ID,
    learnerMap: {
      [IN_GROUP_ID]: { id: IN_GROUP_ID, name: 'In group' },
      [OUTSIDE_GROUP_ID]: { id: OUTSIDE_GROUP_ID, name: 'Outside group' },
    },
    groupMap: { [GROUP_ID]: { id: GROUP_ID, name: 'Group', member_ids: [IN_GROUP_ID] } },
    contentMap: { [EXERCISE_ID]: { options: { modality } } },
    lessonMap: {
      [LESSON_ID]: { id: LESSON_ID, assignments: lessonAssignments, learner_ids: [] },
    },
    examMap: { [QUIZ_ID]: { id: QUIZ_ID, active } },
    examLearnerStatusMap: {
      [QUIZ_ID]: Object.fromEntries(
        Object.entries(learnerStatuses).map(([learner_id, status]) => [
          learner_id,
          { learner_id, ...status },
        ]),
      ),
    },
  });
  return store;
}

function setLearners(store, params) {
  return store.dispatch('questionDetail/setLearners', {
    questionId: QUESTION_ID,
    classId: CLASS_ID,
    ...params,
  });
}

async function listedLearnerIds(store, params) {
  const learners = await setLearners(store, params);
  return learners.map(learner => learner.id).sort();
}

const practiceQuiz = { exerciseId: EXERCISE_ID, lessonId: LESSON_ID };
const coachQuiz = { quizId: QUIZ_ID };

describe.each([
  ['a practice quiz', practiceQuiz],
  ['a coach quiz', coachQuiz],
])('questionDetail/actions setLearners for %s', (_, contentParams) => {
  beforeEach(() => {
    client.__reset();
  });

  it("requests only each learner's latest attempt", async () => {
    client.__setPayload([]);
    await setLearners(makeStore(), contentParams);
    expect(client.mock.calls[0][0].params).toEqual(expect.objectContaining({ latest: true }));
  });

  it('lists only learners in the group for a group report', async () => {
    client.__setPayload([{ user: IN_GROUP_ID, item: QUESTION_ID, correct: 0 }]);
    const ids = await listedLearnerIds(makeStore(), { ...contentParams, groupId: GROUP_ID });
    expect(ids).toEqual([IN_GROUP_ID]);
  });
});

describe('questionDetail/actions setLearners for an exercise', () => {
  beforeEach(() => {
    client.__reset();
  });

  it('requests every attempt', async () => {
    client.__setPayload([]);
    await setLearners(makeStore({ modality: null }), { exerciseId: EXERCISE_ID });
    expect(client.mock.calls[0][0].params).not.toHaveProperty('latest');
  });
});

describe('questionDetail/actions setLearners for a practice quiz in a class report', () => {
  it('lists only learners the lesson is assigned to', async () => {
    client.__setPayload([
      { user: IN_GROUP_ID, item: QUESTION_ID, correct: 0 },
      { user: OUTSIDE_GROUP_ID, item: QUESTION_ID, correct: 0 },
    ]);
    const ids = await listedLearnerIds(makeStore({ lessonAssignments: [GROUP_ID] }), practiceQuiz);
    expect(ids).toEqual([IN_GROUP_ID]);
  });

  it('lists every learner when the lesson is assigned to the class', async () => {
    client.__setPayload([]);
    const ids = await listedLearnerIds(makeStore(), practiceQuiz);
    expect(ids).toEqual([IN_GROUP_ID, OUTSIDE_GROUP_ID].sort());
  });
});

describe('questionDetail/actions setLearners for an active coach quiz', () => {
  const SUBMITTED_ID = IN_GROUP_ID;
  const IN_PROGRESS_ID = OUTSIDE_GROUP_ID;

  function activeQuizStore(active, { retakeSubmitted = false } = {}) {
    return makeStore({
      active,
      learnerStatuses: {
        [SUBMITTED_ID]: { status: STATUSES.completed, submitted: true },
        [IN_PROGRESS_ID]: { status: STATUSES.started, submitted: retakeSubmitted },
      },
    });
  }

  it('lists only learners who submitted the quiz', async () => {
    client.__setPayload([]);
    const ids = await listedLearnerIds(activeQuizStore(true), coachQuiz);
    expect(ids).toEqual([SUBMITTED_ID]);
  });

  it('lists a learner retaking the quiz whose submitted attempt is returned', async () => {
    client.__setPayload([{ user: IN_PROGRESS_ID, item: QUESTION_ID, correct: 0 }]);
    const ids = await listedLearnerIds(activeQuizStore(true, { retakeSubmitted: true }), coachQuiz);
    expect(ids).toEqual([SUBMITTED_ID, IN_PROGRESS_ID].sort());
  });

  it('lists a learner retaking the quiz whose submitted try skipped the question', async () => {
    client.__setPayload([]);
    const learners = await setLearners(activeQuizStore(true, { retakeSubmitted: true }), coachQuiz);
    const retaking = learners.find(learner => learner.id === IN_PROGRESS_ID);
    expect(retaking).toEqual(expect.objectContaining({ noattempt: true }));
  });

  it('lists learners still taking the quiz once it is closed', async () => {
    client.__setPayload([]);
    const ids = await listedLearnerIds(activeQuizStore(false), coachQuiz);
    expect(ids).toEqual([SUBMITTED_ID, IN_PROGRESS_ID].sort());
  });
});
