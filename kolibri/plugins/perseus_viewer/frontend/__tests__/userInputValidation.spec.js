import fixtures from '../../../../../integration_testing/viewer_sandbox/frontend/__fixtures__/perseus';
import { isValidUserInput } from '../userInputValidation';

function fixtureQuestion(category) {
  return JSON.parse(fixtures.find(fixture => fixture.category === category).item).question;
}

describe('isValidUserInput', () => {
  it('accepts a dropdown selection', () => {
    expect(isValidUserInput({ type: 'dropdown' }, { value: 1 })).toBe(true);
  });

  it('validates group answers using declared child widget types', () => {
    const widgets = { 'dropdown 03': { type: 'dropdown' } };
    const group = { type: 'group', options: { widgets } };
    expect(isValidUserInput(group, { 'dropdown 03': { value: 1 } })).toBe(true);
    expect(isValidUserInput(group, { 'dropdown 03': { value: '1' } })).toBe(false);
  });

  it.each([
    ['an undeclared child', { 'dropdown 04': { value: 1 } }],
    ['an image child', { 'image 1': {} }],
  ])('rejects a group answer for %s', (_, answer) => {
    const widgets = { 'dropdown 03': { type: 'dropdown' }, 'image 1': { type: 'image' } };
    const group = { type: 'group', options: { widgets } };
    expect(isValidUserInput(group, answer)).toBe(false);
  });

  it('rejects a dropdown selection outside its choices', () => {
    const { widgets } = fixtureQuestion('Dropdown');
    const id = Object.keys(widgets).find(key => key.startsWith('dropdown'));
    const widget = widgets[id];
    const { length } = widget.options.choices;
    expect(isValidUserInput(widget, { value: 0 })).toBe(true);
    expect(isValidUserInput(widget, { value: length })).toBe(true);
    expect(isValidUserInput(widget, { value: length + 1 })).toBe(false);
    expect(isValidUserInput(widget, { value: -1 })).toBe(false);
    expect(isValidUserInput(widget, { value: 1.5 })).toBe(false);
  });

  it('requires one answer entry per rubric marker', () => {
    const { widgets } = fixtureQuestion('Label image');
    const [widget] = Object.values(widgets);
    const markers = widget.options.markers.map(({ label }) => ({ label }));
    expect(isValidUserInput(widget, { markers })).toBe(true);
    expect(isValidUserInput(widget, { markers: [] })).toBe(false);
  });

  it('accepts a static child in a group answer but no standalone static answer', () => {
    const widgets = {
      'dropdown 1': { type: 'dropdown', static: true },
      'dropdown 2': { type: 'dropdown' },
    };
    const group = { type: 'group', options: { widgets } };
    const answer = { 'dropdown 1': { value: 1 }, 'dropdown 2': { value: 2 } };
    expect(isValidUserInput(group, answer)).toBe(true);
    expect(isValidUserInput(widgets['dropdown 1'], { value: 1 })).toBe(false);
  });

  it('accepts table arrays and rejects input for a missing widget definition', () => {
    expect(isValidUserInput({ type: 'table' }, [['3']])).toBe(true);
    expect(isValidUserInput(null, [['3']])).toBe(false);
  });

  it.each([
    ['an image', { type: 'image', options: {} }, {}],
    ['an ungraded widget', { type: 'dropdown', graded: false }, { value: 1 }],
    ['null input for input-number', { type: 'input-number' }, null],
  ])('rejects %s', (_, widget, input) => {
    expect(isValidUserInput(widget, input)).toBe(false);
  });

  it.each(['anything', null])('accepts %j for a deprecated-standin', input => {
    expect(isValidUserInput({ type: 'deprecated-standin', options: {} }, input)).toBe(true);
  });
});
