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
  // The difficult questions endpoints do not return questions in exercise order
  const difficultQuestions = [
    { item: 'c', correct: 0, total: 2 },
    { item: 'a', correct: 1, total: 2 },
    { item: 'b', correct: 1, total: 2 },
  ];

  async function questionTitles(options) {
    ContentNodeResource.retrieve.mockResolvedValue({
      title: 'Adding fractions',
      assessmentmetadata: { assessment_item_ids: ['a', 'b', 'c'] },
    });
    const store = {
      commit: jest.fn(),
      rootState: {
        classSummary: { contentMap: { exercise: { node_id: 'node', options } } },
      },
    };
    const stats = await setItemStats(store, { classId: 'class', exerciseId: 'exercise' });
    return stats.map(stat => [stat.question_id, stat.title]);
  }

  it('numbers questions from 1 by their position in the exercise', async () => {
    ExerciseDifficulties.fetchDifficultQuestions.mockResolvedValue(difficultQuestions);

    expect(await questionTitles({})).toEqual([
      ['c', 'Adding fractions (3)'],
      ['a', 'Adding fractions (1)'],
      ['b', 'Adding fractions (2)'],
    ]);
  });

  it('numbers questions from 1 by their position in a practice quiz', async () => {
    PracticeQuizDifficulties.fetchDifficultQuestions.mockResolvedValue(difficultQuestions);

    expect(await questionTitles({ modality: Modalities.QUIZ })).toEqual([
      ['a', 'Adding fractions (1)'],
      ['b', 'Adding fractions (2)'],
      ['c', 'Adding fractions (3)'],
    ]);
  });
});
