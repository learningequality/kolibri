import { interpret } from 'xstate';
import { Presets } from 'kolibri/constants';
import { wizardMachine } from '../wizardMachine';

describe('wizardMachine', () => {
  it('returns to the setup choice when no value is supplied and advances once a choice is made', () => {
    const service = interpret(wizardMachine).start();
    service.send('CONTINUE');

    service.send('CONTINUE');
    expect(service.getSnapshot().value).toBe('howAreYouUsingKolibri');

    service.send({ type: 'CONTINUE', value: Presets.PERSONAL });
    expect(service.getSnapshot().value).toBe('defaultLanguage');
  });
});
