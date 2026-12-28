import { defineWorkflow, manual, pullRequest, push } from '@tanstack-source/ci'

export default defineWorkflow('barcheck', {
  on: [pullRequest(), push({ branches: ['main'] }), manual()],
}).job('offline', {
  // Official Python 3.13 slim Bookworm image. Tests use checked-in fixtures and mock HTTP.
  image: 'docker.io/library/python@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7',
  size: 'small',
  timeoutMinutes: 5,
  egress: [],
  steps: [
    { name: 'Interpreter', run: 'python3 --version' },
    { name: 'Validation, reconciliation and catalog tests', run: 'python3 -m unittest discover -s tests -v' },
  ],
})
