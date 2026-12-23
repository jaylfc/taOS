### Added

- Containers that taOS creates, or that an admin puts under taOS on a paired worker, are recorded on the controller. A paired worker can fetch a coding sessions credential for them with no question; each can be switched off in Cluster > Devices and then stays off. Cluster > Devices also has "Add a container" for one made by hand, and "Continue" after a machine is paired again.
- Such a credential is renewed daily and dies within 24 hours, so a copied container or file does not last. A container that sends nothing for 10 minutes shows as "not sending" in the list.
- Containers with the same name keep their own session rows, a renewed credential no longer makes sessions disappear for a moment, and a container that is set aside can still be switched off.
