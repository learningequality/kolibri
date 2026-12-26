
import { render, screen } from '@testing-library/vue';
import ProgressIcon from '../ProgressIcon';

describe('ProgressIcon', () => {
  it('does not display an icon when progress is below zero', () => {
    render(ProgressIcon, {
      props: {
        progress: -1,
      },
    });

    expect(screen.queryByLabelText('In progress')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Completed')).not.toBeInTheDocument();
  });

  it('displays an in-progress icon when progress is between zero and one', () => {
    render(ProgressIcon, {
      props: {
        progress: 0.1,
      },
    });

    expect(screen.getByLabelText('In progress')).toBeInTheDocument();
  });

  it('displays a completed icon when progress equals one', () => {
    render(ProgressIcon, {
      props: {
        progress: 1,
      },
    });

    expect(screen.getByLabelText('Completed')).toBeInTheDocument();
  });

  it('displays a completed icon when progress is greater than one', () => {
    render(ProgressIcon, {
      props: {
        progress: 2,
      },
    });

    expect(screen.getByLabelText('Completed')).toBeInTheDocument();
  });
});
