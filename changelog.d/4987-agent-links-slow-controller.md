### Fixed

- **Agents run on** under Cluster > Devices also appears when the controller needs longer than ten seconds to answer. The page no longer asks again while an answer is still on its way, which had thrown away each slow one. A read that gets no answer at all ends after 30 seconds, so the next one can start.
