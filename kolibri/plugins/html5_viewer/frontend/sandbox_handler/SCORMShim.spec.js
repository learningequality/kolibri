import flatMap from 'lodash/flatMap';
import Mediator from 'kolibri-sandbox/mediator';
import SCORMShim from './SCORMShim';

describe('SCORM shim', () => {
  let scorm;
  let mediator;
  beforeEach(() => {
    // The shim traces every SCORM API call at debug level, which jest-fail-on-console
    // would otherwise treat as a failure.
    jest.spyOn(console, 'debug').mockImplementation(() => {});
    mediator = new Mediator(window);
    scorm = new SCORMShim(mediator);
  });
  afterEach(() => {
    mediator.destroy();
    jest.restoreAllMocks();
  });
  describe('setData', () => {
    it('should set data to an empty state if no data passed in', () => {
      scorm.setData();
      expect(scorm.data).toEqual({});
    });
  });
  describe('setUserData', () => {
    it('should set userData to an empty state if no data passed in', () => {
      scorm.setUserData();
      expect(scorm.userData).toEqual({});
    });
  });
  describe('shim management and instance methods', () => {
    let shim;
    beforeEach(() => {
      shim = scorm.__setShimInterface();
    });
    describe('initialize method', () => {
      it('should set API property on object and its parent', () => {
        const obj = { parent: {} };
        scorm.initialize(obj);
        expect(obj.API).toEqual(scorm.shim);
        expect(obj.parent.API).toEqual(scorm.shim);
      });
    });
    describe('LMSInitialize method', () => {
      it('should return "true"', () => {
        expect(shim.LMSInitialize()).toEqual('true');
      });
      it('should report the restored state, carrying its progress to main', () => {
        const state = { cmi: { core: { lesson_status: 'passed' } } };
        scorm.setData(state);
        const sent = jest.spyOn(mediator, 'sendMessage').mockImplementation();

        shim.LMSInitialize();

        expect(sent).toHaveBeenCalledWith({
          nameSpace: 'sandbox',
          event: scorm.events.SHIMSTATEUPDATE,
          data: { shim: 'SCORM', state, progress: 1 },
        });
      });
    });
    describe('LMSSetValue and LMSGetValue methods', () => {
          it.each([
          [59.999, '00:01:00'],
          [3599.999, '01:00:00'],
          [61.25, '00:01:01.25'],
          [35999999.995, ''],
        ])('should format cmi.core.total_time for %s seconds as "%s"', (timeSpent, expected) => {
          scorm.setUserData({ timeSpent });
          shim.LMSInitialize('');
          expect(shim.LMSGetValue('cmi.core.total_time')).toBe(expected);
        });

      const types = [
        'true-false',
        'choice',
        'fill-in',
        'matching',
        'performance',
        'sequencing',
        'likert',
        'numeric',
      ];
      const results = ['correct', 'wrong', 'unanticipated', 'neutral'];
      const statuses = ['passed', 'completed', 'failed', 'incomplete', 'browsed', 'not attempted'];
      const objectivesValues = flatMap(statuses, (s, i) => [
        ['cmi.objectives.' + i + '.id', `id${i}`],
        ['cmi.objectives.' + i + '.score.raw', 1 + i],
        ['cmi.objectives.' + i + '.score.min', 0],
        ['cmi.objectives.' + i + '.score.max', 10],
        ['cmi.objectives.' + i + '.status', s],
      ]);
      const interactionsValues = flatMap(types, (t, i) => [
        ['cmi.interactions.' + i + '.id', `id${i}`],
      ]);
      const values = [
        ['cmi.core.lesson_location', 'somewhere'],
        ['cmi.core.score.raw', 5],
        ['cmi.core.score.min', 0],
        ['cmi.core.score.max', 10],
        ['cmi.suspend_data', 'suspension'],
        ['cmi.comments', 'learning here'],
        ...statuses.map(status => ['cmi.core.lesson_status', status]),
        ...objectivesValues,
        ...interactionsValues,
      ];
      const writeOnlyInteractionsValues = flatMap(types, (t, i) => [
        ['cmi.interactions.' + i + '.time', '10:57:54'],
        ['cmi.interactions.' + i + '.type', t],
        ['cmi.interactions.' + i + '.weighting', 0.5],
        ['cmi.interactions.' + i + '.student_response', 3],
        ...results.map(r => ['cmi.interactions.' + i + '.result', r]),
        ['cmi.interactions.' + i + '.latency', '9:13:12'],
      ]);
      const notImplementedValues = [
        ['cmi.student_preference.audio', 3],
        ['cmi.student_preference.speed', 1],
        ['cmi.student_preference.text', 1],
      ];
      it.each(values)('should set and get %s properly', (key, value) => {
        shim.LMSSetValue(key, value);
        expect(shim.LMSGetValue(key)).toEqual(value);
      });
      it.each(writeOnlyInteractionsValues)(
        'should set without errors, but not get %s properly for write only properties',
        (key, value) => {
          shim.LMSSetValue(key, value);
          expect(shim.LMSGetLastError()).toEqual(0);
          expect(shim.LMSGetValue(key)).toEqual('');
          expect(shim.LMSGetLastError()).toEqual('404');
        },
      );
      it.each(notImplementedValues)(
        'should set with errors, and get %s with errors for not implemented properties',
        (key, value) => {
          shim.LMSSetValue(key, value);
          expect(shim.LMSGetLastError()).toEqual('401');
          expect(shim.LMSGetValue(key)).toEqual('');
          expect(shim.LMSGetLastError()).toEqual('401');
        },
      );
      it('should read language from the userData', () => {
        const language = 'fr-fr';
        scorm.userData.language = language;
        expect(shim.LMSGetValue('cmi.student_preference.language')).toEqual(language);
      });
      it('should count interactions properly', () => {
        interactionsValues.forEach(([k, v]) => shim.LMSSetValue(k, v));
        expect(shim.LMSGetValue('cmi.interactions._count')).toEqual(interactionsValues.length);
      });
      it('should count objectives properly', () => {
        statuses.map((s, i) => shim.LMSSetValue('cmi.objectives.' + i + '.id', `id${s}`));
        expect(shim.LMSGetValue('cmi.objectives._count')).toEqual(statuses.length);
      });
      it('should count objectives in an interaction properly', () => {
        shim.LMSSetValue('cmi.interactions.0.id', 'test');
        statuses.map((s, i) =>
          shim.LMSSetValue('cmi.interactions.0.objectives.' + i + '.id', `id${s}`),
        );
        expect(shim.LMSGetValue('cmi.interactions.0.objectives._count')).toEqual(statuses.length);
      });
    });
    describe('getProgress method', () => {
      it('should report no progress until the content says something', () => {
        expect(scorm.getProgress()).toBeNull();
      });
      it('should scale a raw score between its reported min and max', () => {
        shim.LMSSetValue('cmi.core.score.min', 2);
        shim.LMSSetValue('cmi.core.score.max', 12);
        shim.LMSSetValue('cmi.core.score.raw', 7);
        expect(scorm.getProgress()).toEqual(0.5);
      });
      it('should treat a raw score as a percentage when min and max are unset', () => {
        shim.LMSSetValue('cmi.core.score.raw', 25);
        expect(scorm.getProgress()).toEqual(0.25);
      });
      it('should fall back to lesson_status when no score is reported', () => {
        shim.LMSSetValue('cmi.core.lesson_status', 'passed');
        expect(scorm.getProgress()).toEqual(1);
      });
      it('should report full progress when lesson_status is completed', () => {
        shim.LMSSetValue('cmi.core.lesson_status', 'completed');
        expect(scorm.getProgress()).toEqual(1);
      });
      it('should prefer a reported score over lesson_status', () => {
        shim.LMSSetValue('cmi.core.lesson_status', 'passed');
        shim.LMSSetValue('cmi.core.score.raw', 50);
        expect(scorm.getProgress()).toEqual(0.5);
      });
    });
  });
});
