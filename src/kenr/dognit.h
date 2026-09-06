#ifndef DOGS_DOGNIT_H
#define DOGS_DOGNIT_H

/* Walk the descriptor table, bind each instance to its driver, run probe.
 * Returns 0 on success, negative on any binding/probe failure.
 * Milestone 1 has one entry (the PL011 console).
 */
int dognit_all(void);

#endif
