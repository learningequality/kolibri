import Modalities from 'kolibri-constants/Modalities';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import ExamResource from 'kolibri-common/apiResources/ExamResource';
import { fetchExamWithContent } from 'kolibri-common/quizzes/utils';
import ExerciseDifficulties from '../../../apiResources/exerciseDifficulties';
import PracticeQuizDifficulties from '../../../apiResources/practiceQuizDifficulties';
import QuizDifficulties from '../../../apiResources/quizDifficulties';
import { setItemStats } from '../actions';

jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri-common/apiResources/ExamResource');
jest.mock('kolibri-common/quizzes/utils');
jest.mock('../../../apiResources/exerciseDifficulties');
jest.mock('../../../apiResources/practiceQuizDifficulties');
jest.mock('../../../apiResources/quizDifficulties');

describe('questionList/actions setItemStats for a quiz', () => {
  it('titles questions with their exercise name when they have no title', async () => {
    ExamResource.retrieve.mockResolvedValue({ id: 'quiz' });
    fetchExamWithContent.mockResolvedValue({
      exam: {
        id: 'quiz',
        question_sources: [
          {
            questions: [
              { item: 'q1:ex1', exercise_id: 'ex1', counter_in_exercise: 5, title: '' },
              { item: 'q2:ex1', exercise_id: 'ex1', counter_in_exercise: 6, title: 'Warm-up' },
            ],
          },
        ],
      },
      exercises: [{ id: 'ex1', title: 'Adding fractions' }],
    });
    QuizDifficulties.fetchDifficultQuestions.mockResolvedValue([]);
    const store = { commit: jest.fn() };

    const stats = await setItemStats(store, { classId: 'class', quizId: 'quiz' });

    expect(stats.map(stat => stat.title)).toEqual(['Adding fractions (5)', 'Warm-up']);
  });
});

describe('questionList/actions setItemStats for an exercise', () => {
  function makeStore(options = {}) {
    return {
      commit: jest.fn(),
      rootState: {
        classSummary: { contentMap: { exercise: { node_id: 'node', options } } },
      },
    };
  }

  beforeEach(() => {
    ContentNodeResource.retrieve.mockResolvedValue({
      title: 'Skeletal Structure',
      assessmentmetadata: { assessment_item_ids: ['a', 'b', 'c'] },
    });
  });

  it('numbers each question by its position in the exercise', async () => {
    ExerciseDifficulties.fetchDifficultQuestions.mockResolvedValue([
      { item: 'a', correct: 0, total: 1 },
      { item: 'b', correct: 0, total: 1 },
      { item: 'c', correct: 0, total: 1 },
    ]);

    const stats = await setItemStats(makeStore(), { classId: 'class', exerciseId: 'exercise' });

    expect(stats.map(stat => stat.title)).toEqual([
      'Skeletal Structure (1)',
      'Skeletal Structure (2)',
      'Skeletal Structure (3)',
    ]);
  });

  it('numbers practice quiz questions from 1', async () => {
    PracticeQuizDifficulties.fetchDifficultQuestions.mockResolvedValue([]);

    const stats = await setItemStats(makeStore({ modality: Modalities.QUIZ }), {
      classId: 'class',
      exerciseId: 'exercise',
    });

    expect(stats.map(stat => stat.title)).toEqual([
      'Skeletal Structure (1)',
      'Skeletal Structure (2)',
      'Skeletal Structure (3)',
    ]);
  });
});
