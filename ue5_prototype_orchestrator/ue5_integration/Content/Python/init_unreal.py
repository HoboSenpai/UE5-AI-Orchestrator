from __future__ import annotations

import unreal


@unreal.uclass()
class PrototypeAssetAndTableValidator(unreal.EditorValidatorBase):
    """Validates prototype DataTables and imported assets under /Game/Prototype/ or /Game/Data/."""

    @unreal.ufunction(override=True)
    def can_validate(self, usecase: unreal.DataValidationUsecase) -> bool:
        return usecase in (
            unreal.DataValidationUsecase.MANUAL,
            unreal.DataValidationUsecase.SAVE,
        )

    @unreal.ufunction(override=True)
    def can_validate_asset(self, asset: unreal.Object) -> bool:
        path = asset.get_path_name()
        return path.startswith("/Game/Data/") or path.startswith("/Game/Prototype/")

    @unreal.ufunction(override=True)
    def validate_loaded_asset(
        self,
        asset: unreal.Object,
        validation_errors: unreal.Array,
    ) -> unreal.DataValidationResult:
        if isinstance(asset, unreal.DataTable):
            row_names = unreal.DataTableFunctionLibrary.get_data_table_row_names(asset)
            if not row_names:
                self.asset_fails(
                    asset,
                    f"DataTable '{asset.get_name()}' has zero rows.",
                    validation_errors,
                )
                return unreal.DataValidationResult.INVALID
        return unreal.DataValidationResult.VALID


def register_orchestrator_validators() -> None:
    subsystem = unreal.EditorValidatorSubsystem.get_editor_validator_subsystem()
    if subsystem is None:
        unreal.log_warning("EditorValidatorSubsystem unavailable; enable DataValidation plugin.")
        return

    for existing in list(subsystem.get_validators()):
        if isinstance(existing, PrototypeAssetAndTableValidator):
            subsystem.remove_validator(existing)

    subsystem.add_validator(PrototypeAssetAndTableValidator())
    unreal.log("Registered PrototypeAssetAndTableValidator.")


if __name__ == "__main__":
    register_orchestrator_validators()
