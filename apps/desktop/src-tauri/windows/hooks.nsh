; The language picked in the installer becomes the language of AETHER, unless the user chooses another one in Settings.
; Read by backend/aether/core/language.py.
!macro NSIS_HOOK_POSTINSTALL
  ${If} $LANGUAGE == 1045
    WriteRegStr HKCU "Software\AETHER" "InstallLanguage" "pl"
  ${Else}
    WriteRegStr HKCU "Software\AETHER" "InstallLanguage" "en"
  ${EndIf}
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  DeleteRegValue HKCU "Software\AETHER" "InstallLanguage"
  DeleteRegKey /ifempty HKCU "Software\AETHER"
!macroend
