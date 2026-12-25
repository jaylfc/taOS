### Fixed

- knowledge item notices now go only to the person the item belongs to: the ``user_id`` on the item determines the recipient, and only subscriptions whose agent owner matches that recipient receive the notice; if no subscriptions match, a general notice is sent to the recipient
