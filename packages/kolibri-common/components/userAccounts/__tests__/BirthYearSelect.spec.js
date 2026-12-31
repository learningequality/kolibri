import { render, screen } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import BirthYearSelect from '../BirthYearSelect';
import '@testing-library/jest-dom';

const { birthYearLabel$ } = coreStrings;

describe('BirthYearSelect', () => {
  it('does not render as invalid when no invalid state is passed in', () => {
    render(BirthYearSelect);
    const select = screen.getByText(birthYearLabel$()).closest('.ui-select');
    expect(select).not.toHaveClass('is-invalid');
  });

  it('renders as invalid when the caller passes an invalid state', () => {
    render(BirthYearSelect, { props: { invalid: true, invalidText: 'Invalid year' } });
    const select = screen.getByText(birthYearLabel$()).closest('.ui-select');
    expect(select).toHaveClass('is-invalid');
  });
});
