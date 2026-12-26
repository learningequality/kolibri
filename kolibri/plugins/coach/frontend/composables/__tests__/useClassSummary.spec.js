import { reactive } from 'vue';
import { getReactiveRoute } from 'kolibri/router';
import { handleApiError } from 'kolibri/utils/appError';
import useClassSummary from '../useClassSummary';

jest.mock('kolibri/router', () => ({
  getReactiveRoute: jest.fn(),
}));

jest.mock('kolibri/utils/appError', () => ({
  handleApiError: jest.fn(),
}));

jest.mock('../../store', () => ({
  state: {
    classSummary: {
      id: 'class_1',
      name: 'Class 1',
      learnerMap: { learner_1: { id: 'learner_1', name: 'Learner 1' } },
      lessonMap: { lesson_1: { id: 'lesson_1', title: 'Lesson 1' } },
      examMap: { quiz_1: { id: 'quiz_1', title: 'Quiz 1' } },
      groupMap: { group_1: { id: 'group_1', name: 'Group 1' } },
      contentMap: { resource_1: { content_id: 'resource_1', title: 'Resource 1' } },
    },
  },
  getters: {
    'classSummary/getRecipientNamesForExam': jest.fn(),
  },
}));

describe('useClassSummary', () => {
  beforeEach(() => {
    handleApiError.mockClear();
  });

  it('returns reactive records when all route params exist in classSummary', () => {
    getReactiveRoute.mockReturnValue(
      reactive({
        params: {
          classId: 'class_1',
          learnerId: 'learner_1',
          lessonId: 'lesson_1',
          quizId: 'quiz_1',
          groupId: 'group_1',
          resourceId: 'resource_1',
        },
      }),
    );

    const { learner, lesson, quiz, group, content } = useClassSummary();
    expect(learner.value).toEqual({ id: 'learner_1', name: 'Learner 1' });
    expect(lesson.value).toEqual({ id: 'lesson_1', title: 'Lesson 1' });
    expect(quiz.value).toEqual({ id: 'quiz_1', title: 'Quiz 1' });
    expect(group.value).toEqual({ id: 'group_1', name: 'Group 1' });
    expect(content.value).toEqual({ content_id: 'resource_1', title: 'Resource 1' });
    expect(handleApiError).not.toHaveBeenCalled();
  });

  it.each([
    ['learnerId', 'missing_learner'],
    ['lessonId', 'missing_lesson'],
    ['quizId', 'missing_quiz'],
    ['groupId', 'missing_group'],
    ['resourceId', 'missing_resource'],
    ['exerciseId', 'missing_exercise'],
  ])('calls handleApiError when %s is missing from classSummary', (param, value) => {
    getReactiveRoute.mockReturnValue(
      reactive({
        params: {
          classId: 'class_1',
          [param]: value,
        },
      }),
    );

    useClassSummary();
    expect(handleApiError).toHaveBeenCalledWith({ error: '', shouldThrow: false });
  });

  it('does not call handleApiError when classSummary is loaded for a different class', () => {
    getReactiveRoute.mockReturnValue(
      reactive({
        params: {
          classId: 'other_class',
          learnerId: 'missing_learner',
        },
      }),
    );

    useClassSummary();
    expect(handleApiError).not.toHaveBeenCalled();
  });
});
